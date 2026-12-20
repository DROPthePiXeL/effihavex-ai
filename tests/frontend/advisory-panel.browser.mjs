import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { basename, dirname, join, relative } from "node:path";
import { promisify } from "node:util";

const [, , browser, screenshot, captureView] = process.argv;
assert.ok(browser, "Pass the path to a Chromium browser executable");
const assets = new URL("../../custom_components/effihavex_ai/panel/", import.meta.url);
const files = new Map(await Promise.all(["advisory-panel.js", "tokens.css", "panel.css", "shadow.js"].map(async (name) =>
  [`/panel/${name}`, await readFile(new URL(name, assets))],
)));

// Runs in a fresh browser profile against a loopback test fixture.
async function exercise(mobile, capture, registration) {
  const assert = (result, message) => { if (!result) throw new Error(message); };
  const waitFor = async (condition, message) => {
    for (let attempt = 0; attempt < 75; attempt += 1) {
      if (condition()) return;
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    throw new Error(message);
  };
  localStorage.removeItem("effihavex-ai:theme");
  const panel = document.createElement(registration.config._panel_custom.name);
  const root = panel.shadowRoot;
  const el = (id) => root.getElementById(id);
  const field = (name) => el("settings").elements.namedItem(name);
  const tariffField = (name) => el("tariff-form").elements.namedItem(name);
  const input = (target, value) => {
    target.value = value;
    target.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const navigate = (view) => root.querySelector(`[data-view="${view}"]`).click();
  const settings = { enabled: false, strategy: "flexible_load", grid_entity_id: "", grid_positive_import: true,
    flexible_load_kw: 1.0, margin_kw: 0.2, max_age_seconds: 90, battery_power_entity_id: "",
    battery_positive_discharge: true, battery_soc_entity_id: "", battery_capacity_kwh: 0,
    min_soc: 20, max_soc: 90, max_charge_kw: 0, max_discharge_kw: 0, discharge_efficiency: 0.9 };
  const ready = { status: "ready", issues: [] };
  const initial = { mode: "monitor", settings, stopped: false, history: [], health: { available: true, message: null },
    sources: { power: [
      { entity_id: "sensor.fixture_grid", name: "Test meter", unit: "W" },
      { entity_id: "sensor.fixture_import", name: "Test import", unit: "W" },
      { entity_id: "sensor.fixture_export", name: "Test export", unit: "kW" },
    ], percent: [] },
    recommendation: null, readiness: { status: "blocked", issues: [{ code: "configuration_required", signal: null }] },
    configuration_revision: "legacy", integration_version: "0.8.2", worker: { status: "not_configured" } };
  const expires = () => new Date(Date.now() + 120_000).toISOString();
  let dashboard = initial;
  let draft;
  let releaseEvaluation;
  let recorderAvailable = true;
  let recorderRequestFailed = false;
  let tariffSettings = { schema_version: 1, active_profile_id: null, profiles: [] };
  let tariffRevision = "revision-1";
  let tariffDraft;
  let tariffExpired = false;
  let estimateExpired = false;
  let scheduleChangeAt = null;
  const tariffSources = [
    { entity_id: "number.export_rate", name: "Export price", unit: "PLN/MWh", currency: "PLN" },
    { entity_id: "sensor.scheduled_rate", name: "Scheduled rate", unit: "PLN/kWh", currency: "PLN" },
    { entity_id: "sensor.other_currency", name: "Other currency", unit: "EUR/kWh", currency: "EUR" },
  ];
  const rates = (catalog) => {
    const active = catalog.profiles.find((profile) => profile.id === catalog.active_profile_id);
    if (!active) return null;
    const rule = active.calendar?.rules[0];
    const scheduled = rule && (scheduleChangeAt === null || scheduleChangeAt > Date.now());
    const next = new Date(scheduled && scheduleChangeAt !== null ? scheduleChangeAt : Date.now() + 1_202_000).toISOString();
    return {
      currency: active.currency, evaluated_at: new Date().toISOString(),
      import_price: scheduled
        ? { mode: "entity", value: "1.25", status: "ready", observed_at: new Date().toISOString(), valid_until: next }
        : { mode: "manual", value: active.import_price.value, status: "ready", observed_at: null, valid_until: null },
      export_price: scheduled
        ? { mode: "manual", value: rule.export_price.value, status: "ready", observed_at: null, valid_until: next }
        : { mode: "entity", value: "0.25", status: "ready", observed_at: new Date().toISOString(),
          valid_until: tariffExpired ? "2026-01-01T00:00:00Z" : expires() },
      calendar: rule ? {
        time_zone: active.calendar.time_zone, active_rule_id: scheduled ? rule.id : null,
        active_rule_name: scheduled ? rule.name : null, next_change_at: next,
      } : null,
    };
  };
  const tariffDashboard = () => ({
    schema_version: 1, configuration_revision: tariffRevision, settings: tariffSettings, sources: tariffSources,
    quote: rates(tariffSettings),
    estimate: tariffSettings.active_profile_id ? {
      duration_minutes: rates(tariffSettings)?.calendar?.active_rule_id ? 20 : 60,
      currency: "PLN", import_kwh: "0.4", export_kwh: "3.0",
      import_cost: "-0.32", export_value: "0.75", net_cost: "-1.07",
      valid_until: estimateExpired ? "2026-01-01T00:00:00Z" : expires(),
    } : null,
  });
  const calls = [];
  let forecastRevision = "a".repeat(64);
  let forecastSettings = { pv_entity_id: "", base_load_entity_id: "" };
  let forecastFailure;
  let finishForecast;
  const forecastSources = [
    { entity_id: "sensor.fixture_pv", name: "PV", unit: "W" },
    { entity_id: "sensor.fixture_base_load", name: "Base load", unit: "kW" },
  ];
  const forecastDashboard = () => ({
    schema_version: 1, configuration_revision: forecastRevision, sources: forecastSources, settings: forecastSettings,
  });
  const forecastResponse = () => {
    const first = forecastFailure === "fold" ? Date.UTC(2026, 9, 25) : Date.UTC(2026, 11, 17, 12);
    const issued = new Date(first - 1_800_000).toISOString().replace(".000Z", ".123456+00:00");
    const stamp = (hour) => new Date(first + (hour - 12) * 3_600_000).toISOString().replace("Z", "+00:00");
    return {
      schema_version: 1, configuration_revision: forecastRevision, issued_at: issued,
      source: "recorder_hourly_mean", lookback_hours: 336, horizon_hours: 24,
      targets: ["pv", "base_load"].map((role) => ({
        role, status: role === "pv" ? "partial" : "ready", history_hours: 140,
        accuracy: role === "pv" ? { hours: 5, mae_kw: 0.15 } : null,
        latest_ended_at: stamp(11), snapshot_id: "d".repeat(64),
        points: Array.from({ length: 24 }, (_, index) => {
          const gap = role === "pv" && index === 1;
          const recent = role === "base_load" && index === 0;
          return {
            start: stamp(12 + index), end: stamp(13 + index),
            kw: gap ? null : role === "pv" ? Math.max(0, 3.25 - index) : 0.6,
            method: gap ? null : recent ? "persistence" : "daily_profile",
            sample_count: gap ? 0 : recent ? 1 : 7,
          };
        }),
      })),
    };
  };
  let diagnosticsFetches = 0;
  const firstSlot = Date.UTC(2026, 9, 25);
  let timelineScenario;
  let finishTimeline;
  const timelineResponse = () => {
    const instant = (hours) => new Date(firstSlot + hours * 3_600_000).toISOString();
    const data = {
      schema_version: 1, power_kw: "1.25", duration_hours: 1, horizon_hours: 4, profile_name: "Dom", currency: "PLN",
      issued_at: instant(-0.25), as_of: instant(-0.2), expires_at: instant(0),
      status: "partial", reason: null, best_index: 1, valid_count: 3, savings: "1.55",
      candidates: ["1.25", "-0.30", null, "0"].map((amount, index) => {
        const reason = timelineScenario === "gaps" ? "forecast_gap" : !index && timelineScenario === "first-gap"
          ? "import_price_gap" : amount === null ? "export_price_gap" : null;
        return { start: instant(index), end: instant(index + 1), reason, cost: reason ? null : amount,
          grid_kwh: reason ? null : index === 1 ? "0.5" : "1.25", pv_kwh: reason ? null : index === 1 ? "0.75" : "0" };
      }),
    };
    if (timelineScenario === "first-gap") return { ...data, valid_count: 2, savings: null };
    if (timelineScenario === "gaps") return { ...data, valid_count: 0, best_index: null,
      savings: null, status: "unavailable", reason: "no_valid_start" };
    if (timelineScenario === "sources") return { ...data, valid_count: 0, best_index: null,
      savings: null, status: "unavailable", reason: "forecast_sources", candidates: [] };
    return data;
  };
  let discoveryFetches = 0;
  let discoveryUnavailable = false;
  const hass = {
    language: "pl",
    config: { time_zone: "Europe/Warsaw", currency: "PLN" },
    connection: {},
    user: { id: "reader", is_admin: false },
    callWS: async (request) => {
      calls.push(request);
      if (request.type === "effihavex_ai/shadow/dashboard") {
        return { schema_version: 1, stopped: false, records: [],
          sources: [{ entity_id: "sensor.device", name: "Pralka", unit: "W" }] };
      }
      if (request.type === "effihavex_ai/shadow/record") {
        assert(request.device_entity_id === "sensor.device" && request.horizon_hours === 4, "bad shadow inputs");
        return { schema_version: 1, stopped: false, sources: [], records: [
          { id: "one", device_entity_id: request.device_entity_id, recorded_at: "2026-01-01T10:00:00Z",
            start: "2026-01-01T12:00:00Z", end: "2026-01-01T13:00:00Z", power_kw: "1",
            window_start: "2026-01-01T11:00:00Z", window_end: "2026-01-01T15:00:00Z",
            profile_name: "Dom", currency: "PLN", expected_cost: "0.37", valid_count: 4, status: "pending" },
        ] };
      }
      if (request.type === "effihavex_ai/timeline/plan") {
        const { settings: site } = request;
        const hour = (value) => new Date(firstSlot + value * 3_600_000).toISOString();
        assert(Object.keys(request).length === 2 && site.loads.length === 2 && site.objective === "balanced"
          && site.weights.pv === 8 && site.horizon_hours === 4 && site.step_minutes === 30
          && site.loads[0].power_kw === "1.5" && site.loads[1].forbidden[0][0] === 30
          && site.loads[1].interruptible && site.loads[1].min_run_minutes === 30,
        "invalid multi-load request");
        const metrics = { cost: "1.25", grid_kwh: "1", pv_kwh: "1.5", peak_kw: "2", comfort: "0.5" };
        const run = (index, start, end) => ({ id: site.loads[index].id, power_kw: site.loads[index].power_kw,
          start: hour(start), end: hour(end) });
        const plan = { ...metrics, schema_version: 1, objective: site.objective, validated: true, optimal: true,
          evaluated: 12, status: "ready", reason: null, savings: "0.25",
          runs: [run(0, 0, 1), run(1, 0, 0.5), run(1, 2, 2.5)],
          alternatives: [{ ...metrics, objective: site.objective }, { ...metrics, objective: "earliest", cost: "1.5" }] };
        const report = { schema_version: 1, reason: null, issued_at: hour(-0.2), as_of: hour(-0.1),
          expires_at: hour(0), currency: "PLN", profile_name: "Dom", plan };
        if (timelineScenario === "unverified") plan.validated = false;
        if (timelineScenario === "fallback") Object.assign(plan, { optimal: false, status: "fallback", reason: "deadline" });
        if (timelineScenario === "pending") return new Promise((resolve) => { finishTimeline = () => resolve(report); });
        return report;
      }
      if (request.type === "effihavex_ai/timeline/compare") {
        assert(request.power_kw === "1.25" && request.duration_hours === 1 && request.horizon_hours === 4
          && Object.keys(request).length === 4, "run comparison used invalid input or sent additional settings");
        if (timelineScenario === "stale") throw { code: "stale_configuration" };
        if (timelineScenario === "pending") return new Promise((resolve) => { finishTimeline = resolve; });
        return timelineResponse();
      }
      if (request.type === "effihavex_ai/forecast/dashboard") return forecastDashboard();
      if (request.type === "effihavex_ai/forecast/configure") {
        assert(request.configuration_revision === forecastRevision, "forecast save omitted the mapping revision");
        forecastSettings = request.settings;
        forecastRevision = "b".repeat(64);
        return forecastDashboard();
      }
      if (request.type === "effihavex_ai/forecast/generate") {
        assert(request.configuration_revision === forecastRevision && Object.keys(request).length === 2,
          "generation used draft sources or omitted revision");
        if (forecastFailure === "unauthorized") throw { code: "unauthorized" };
        if (forecastFailure === "stale") throw { code: "stale_configuration" };
        if (forecastFailure === "pending") return new Promise((resolve) => { finishForecast = resolve; });
        const report = forecastResponse();
        if (forecastFailure === "bad-revision") report.configuration_revision = "d".repeat(64);
        if (forecastFailure === "missing") {
          for (const [index, target] of report.targets.entries()) {
            target.status = index ? "source_unavailable" : "insufficient_history";
            target.points = [];
            target.snapshot_id = null;
          }
        }
        return report;
      }
      if (request.type === "effihavex_ai/advisory/discovery") {
        assert(Object.keys(request).length === 1, "discovery request included drafts or other data");
        discoveryFetches += 1;
        if (discoveryUnavailable) throw new Error("discovery unavailable");
        return { schema_version: 1, roles: {
          grid_power: [{ entity_id: "sensor.fixture_grid", reason: "signed_power_candidate", confidence: "medium" }],
          grid_import: [{ entity_id: "sensor.fixture_import", reason: "import_power_candidate", confidence: "low" }],
          grid_export: [{ entity_id: "sensor.fixture_export", reason: "export_power_candidate", confidence: "medium" }],
          battery_power: [{ entity_id: "sensor.fixture_power", reason: "battery_power_candidate", confidence: "low", unit: "W" }],
          battery_soc: [{ entity_id: "sensor.fixture_soc", reason: "battery_soc_candidate", confidence: "medium", unit: "%" },
            { entity_id: "light.fixture_bad", reason: "battery_soc_candidate", confidence: "medium" }],
        } };
      }
      if (request.type === "effihavex_ai/development/diagnostics") {
        diagnosticsFetches += 1;
        return {
          schema_version: 1, non_actuating: true,
          build: { product: "0.8.0", integration: "0.8.0", engine: "0.4.4", api: 1,
            frontend: "3859aa219c00", id: "dev-0.8.0", git_revision: null },
          modules: [{ id: "EHX-202", implementation_status: "baseline", validation_status: "unit_tested",
            feature_level: "Offline model", limitations: ["Source-specific detail omitted from reports"] }],
          views: [{ id: "meter-intelligence", available: false, module_id: "EHX-207", reason: "Analiza działa poza panelem." }],
          fast_gate: { status: "pass", checks: [{ id: "core_imports", status: "pass" }] },
          resources: { profile: "balanced", queued_tasks: 0 },
          backend_errors: [{ code: "storage_error", raw_message: "token=backend-secret" }],
          worker: { status: "not_configured" },
          sensitive_entity_id: "sensor.private_fixture",
        };
      }
      if (request.type === "effihavex_ai/tariff/dashboard") return tariffDashboard();
      if (request.type === "effihavex_ai/tariff/forecast") {
        assert(request.hours === 24, "tariff forecast exceeded the configured UI horizon");
        return {
          schema_version: 1, status: "partial", currency: "PLN", revision: tariffRevision,
          windows: Array.from({ length: 9 }, (_, index) => {
            const beginning = Date.UTC(2026, 11, 13, index);
            return { start: new Date(beginning).toISOString(), end: new Date(beginning + 3_600_000).toISOString(),
              import_rate: "-0.80", export_rate: null, export_reason: "entity_validity_unverified" };
          }),
        };
      }
      if (request.type === "effihavex_ai/tariff/preview") {
        assert(request.configuration_revision === tariffRevision, "preview omitted the revision of the edited catalog");
        tariffDraft = request.settings;
        const [profile] = tariffDraft.profiles;
        assert(tariffDraft.schema_version === 1 && tariffDraft.active_profile_id === profile.id, "profile was not activated");
        assert(profile.import_price.mode === "manual" && profile.import_price.value === "-0.80"
          && profile.import_price.entity_id === null, "manual decimal comma was not normalized for the server");
        assert(profile.export_price.mode === "entity" && profile.export_price.value === null
          && profile.export_price.entity_id === "number.export_rate", "preview did not use the selected tariff entity");
        if (profile.calendar) {
          const [rule] = profile.calendar.rules;
          assert(profile.calendar.time_zone === "Europe/Prague"
            && rule.name === "Wieczór" && rule.weekdays.join(",") === "0,2"
            && rule.start === "18:00" && rule.end === "24:00"
            && rule.effective_from === "2026-10-25" && rule.effective_until === "2026-12-31", "calendar times, weekdays or dates did not round-trip");
          assert(rule.import_price.mode === "entity" && rule.import_price.entity_id === "sensor.scheduled_rate"
            && rule.export_price.mode === "manual" && rule.export_price.value === "0.44",
            "calendar directional sources did not round-trip");
          return {
            preview_id: "tariff-preview", expires_at: expires(), quote: rates(tariffDraft),
            changes: [{ field: `profiles.${profile.id}.calendar`, previous: null, value: profile.calendar }],
          };
        }
        return {
          preview_id: "tariff-preview", expires_at: expires(), quote: rates(tariffDraft), changes: [
            { field: `profiles.${profile.id}`, previous: null, value: profile },
            { field: "active_profile_id", previous: null, value: profile.id },
          ],
        };
      }
      if (request.type === "effihavex_ai/tariff/configure") {
        assert(request.preview_id === "tariff-preview" && !request.settings, "tariff apply did not use the validated preview");
        tariffSettings = tariffDraft;
        tariffRevision = tariffDraft.profiles[0].calendar ? "revision-4" : "revision-2";
        return tariffDashboard();
      }
      switch (request.type.split("/").at(-1)) {
        case "preview":
          draft = request.settings;
          assert(draft.enabled, "preview did not use form settings");
          if (draft.grid_source_type === "split") {
            assert(draft.grid_import_entity_id === "sensor.fixture_import" && draft.grid_export_entity_id === "sensor.fixture_export",
              "preview did not use both directed sensors");
          } else {
            assert(draft.grid_source_type === "signed" && draft.grid_entity_id === "sensor.fixture_grid", "preview lost signed source");
          }
          return {
            preview_id: "fixture-preview", expires_at: expires(), readiness: ready,
            changes: Object.entries(draft).filter(([field, value]) => value !== dashboard.settings[field])
              .map(([field, value]) => ({ field, previous: dashboard.settings[field], value })),
          };
        case "configure": {
          assert(request.preview_id === "fixture-preview" && !request.settings, "apply must send only the preview ID");
          const split = draft.grid_source_type === "split";
          dashboard = { ...dashboard, mode: "advisory", settings: draft, readiness: ready, configuration_revision: draft.grid_source_type,
            recommendation: { status: "proposed", action: "enable_flexible_load", reason: "export_surplus",
              id: "fixture-rec", created_at: new Date().toISOString(), expires_at: expires(),
              proposed_kw: 1, readings: split ? { grid_kw: -2.6, grid_import_kw: 0.4, grid_export_kw: 3 } : { grid_kw: -2.6 } } };
          break;
        }
        case "history": {
          assert(Object.keys(request).length === 1, "history must use previously saved sensors");
          if (recorderRequestFailed) throw new Error("Recorder check interrupted");
          const split = dashboard.settings.grid_source_type === "split";
          return {
            schema_version: 1, status: recorderAvailable ? "checked" : "recorder_unavailable",
            configuration_revision: dashboard.configuration_revision,
            start: "2026-12-01T00:00:00+00:00", end: "2026-12-08T00:00:00+00:00",
            expected_buckets: 168, bucket_minutes: 60,
            signals: split ? [{ role: "grid_import", buckets: 143 }, { role: "grid_export", buckets: 0 }]
              : [{ role: "grid_power", buckets: 48 }],
          };
        }
        case "record":
          assert(request.disposition === "manual_applied", "manual record did not send the expected disposition");
          dashboard = { ...dashboard, history: [{ kind: request.disposition, at: new Date().toISOString(),
            recommendation_id: request.recommendation_id, details: {} }] };
          break;
        case "evaluate": {
          const previous = dashboard;
          await new Promise((resolve) => { releaseEvaluation = resolve; });
          return previous;
        }
        case "stop":
          dashboard = { ...dashboard, stopped: true, recommendation: null };
          break;
        case "resume":
          dashboard = { ...dashboard, stopped: false };
          break;
      }
      return dashboard;
    },
  };
  panel.panel = registration;
  panel.hass = hass;
  panel.narrow = mobile;
  panel.route = { prefix: "", path: "/effihavex-ai" };
  document.body.append(panel);
  const version = new URL(registration.config._panel_custom.module_url, location.href).search;
  assert([...root.querySelectorAll("link[rel=stylesheet]")].every((link) => new URL(link.href).search === version),
    "stylesheets did not use the running frontend revision");
  assert(calls.length === 0 && el("loading-text").textContent.includes("administratorów"), "reader entered the panel");
  panel.hass = { ...hass, user: { id: "admin", is_admin: true } };
  await waitFor(() => !el("content").hidden, "dashboard load failed");
  assert(el("live-issues").textContent.includes("Uzupełnij"), "missing readiness instruction");
  await waitFor(() => getComputedStyle(el("shell")).backgroundColor === "rgb(247, 244, 237)", "light theme did not load");
  assert(getComputedStyle(el("shell")).display === (mobile ? "flex" : "grid"), "wrong responsive layout");
  assert(root.querySelectorAll("[data-group]").length === 5 && root.querySelectorAll("[data-view]").length === 33,
    "approved grouped views are missing");
  assert(discoveryFetches === 0, "discovery ran before Settings opened");
  assert(!el("overview-build").hidden && el("overview-build").textContent.includes("0.8.2")
    && el("overview-build").textContent.includes(version.slice(3)), "overview build does not identify the running frontend");
  assert(el("development-banner").textContent.includes("bez sterowania urządzeniami"), "non-actuating banner missing");
  navigate("safety-shadow");
  await waitFor(() => el("shadow-meter")?.options.length === 2, "shadow view did not load");
  el("shadow-meter").value = "sensor.device";
  el("shadow-record").click();
  await waitFor(() => el("shadow-history").textContent.includes("0,37 PLN"), "shadow evidence not shown");
  assert(document.documentElement.scrollWidth <= innerWidth, "shadow layout overflow");
  navigate("meter-intelligence");
  await waitFor(() => el("availability-description").textContent.includes("poza panelem"), "missing backend capability explanation");
  assert(location.hash === "#ehx/meter-intelligence" && !el("view-unavailable").hidden && el("view-optimize").hidden,
    "unavailable view was not routed");
  root.querySelector('[data-group="management"]').click();
  assert(root.querySelector('[data-group="management"]').getAttribute("aria-expanded") === "true"
    && !el("section-management").hidden, "group navigation did not expose system views");
  location.hash = "#ehx/diagnostics";
  await waitFor(() => !el("view-diagnostics").hidden && !el("diagnostic-content").hidden, "direct diagnostic hash did not load");
  assert(el("diagnostic-build").textContent.includes("dev-0.8.0") && el("diagnostic-modules").textContent.includes("EHX-202"),
    "packaged build and module status were not displayed");
  assert(el("diagnostic-timings").textContent.includes("development/diagnostics")
    && el("diagnostic-errors").textContent.includes("storage_error"), "diagnostic timings or error codes missing");
  const report = panel._exportableReport();
  assert(report.includes("storage_error") && !report.includes("private_fixture") && !report.includes("backend-secret")
    && !report.includes("Source-specific detail"), "report contained unsanitized fields");
  el("refresh").click();
  await waitFor(() => diagnosticsFetches >= 2 && !el("refresh").disabled, "refresh did not request diagnostics");
  navigate("system");
  assert(root.querySelector("[data-view=system]").getAttribute("aria-current") === "page", "missing current view");
  assert(field("grid_source_type").value === "signed" && !el("signed-grid-fields").hidden && el("split-grid-fields").hidden,
    "legacy payload did not open signed settings");
  await waitFor(() => field("grid_entity_id").querySelector("optgroup"), "discovery did not populate Settings");
  assert(discoveryFetches === 1 && field("grid_entity_id").value === "", "discovery changed the draft");
  assert(field("grid_entity_id").querySelector("optgroup option").value === "sensor.fixture_grid"
    && field("grid_import_entity_id").querySelector("optgroup option").value === "sensor.fixture_import"
    && field("grid_export_entity_id").querySelector("optgroup option").value === "sensor.fixture_export",
  "discovery discarded role-specific candidates");
  assert(el("battery-fields").hidden && field("battery_soc_entity_id").options.length === 2,
    "discovery opened optional battery setup or accepted an incompatible entity domain");
  input(field("grid_entity_id"), "sensor.fixture_grid");
  assert(el("grid_entity_id-discovery").textContent.includes("sensor.fixture_grid")
    && !el("grid_entity_id-discovery").hidden, "selected candidate did not explain its provenance");
  discoveryUnavailable = true;
  el("discovery-refresh").click();
  await waitFor(() => discoveryFetches === 2 && !el("discovery-status").hidden && !el("discovery-refresh").disabled,
    "failed discovery hid manual setup");
  discoveryUnavailable = false;
  el("discovery-refresh").click();
  await waitFor(() => discoveryFetches === 3 && el("discovery-status").hidden, "suggestions did not refresh");
  assert(field("grid_entity_id").value === "sensor.fixture_grid" && !field("enabled").checked,
    "refresh changed saved or draft settings");
  input(field("strategy"), "battery");
  field("strategy").dispatchEvent(new Event("change", { bubbles: true }));
  input(field("battery_power_entity_id"), "sensor.fixture_grid");
  assert(!el("source-conflict").hidden && field("grid_entity_id").getAttribute("aria-invalid") === "true"
    && el("preview-submit").disabled, "duplicate grid and battery mapping remained previewable");
  const beforeConflict = calls.length;
  el("settings").requestSubmit();
  assert(calls.length === beforeConflict, "a conflicting draft reached the server");
  input(field("strategy"), "flexible_load");
  field("strategy").dispatchEvent(new Event("change", { bubbles: true }));
  assert(el("battery-fields").hidden && el("source-conflict").hidden && !el("preview-submit").disabled,
    "an inactive battery caused a mapping conflict");
  input(field("battery_power_entity_id"), "");
  field("enabled").click();
  field("grid_entity_id").value = "sensor.fixture_grid";
  el("settings").requestSubmit();
  await waitFor(() => !el("apply").disabled, "valid preview not available");
  assert(el("diff").textContent.includes("Nie → Tak") && el("preview-state").textContent.includes("gotowe"), "preview missing differences or readiness");
  assert(root.activeElement === el("preview-title"), "preview keyboard focus was not moved");
  field("flexible_load_kw").dispatchEvent(new Event("input", { bubbles: true }));
  assert(el("preview").hidden, "editing did not revoke the visible preview");
  el("settings").requestSubmit();
  await waitFor(() => !el("apply").disabled, "second preview not available");
  el("apply").click();
  await waitFor(() => el("mode").textContent === "Tryb doradczy" && !el("safety-toggle").disabled, "preview not applied");
  el("theme").value = "contrast";
  el("theme").dispatchEvent(new Event("change"));
  assert(getComputedStyle(el("shell")).backgroundColor === "rgb(255, 255, 255)", "high-contrast theme not applied");
  navigate("overview");
  assert(!el("measured").hidden && el("grid").textContent === "2,6 kW", "missing localized measured snapshot");
  assert(el("grid-origin").hidden && el("grid-export-metric").hidden, "signed mode displayed derived readings");
  assert(!calls.some(({ type }) => type.endsWith("/history")), "history ran without a request");
  el("check-recorder").click();
  await waitFor(() => el("recorder-signals").textContent.includes("48 / 168"), "Recorder did not display signed coverage");
  assert(el("recorder-range").textContent.includes("UTC") && !el("recorder-range").hidden, "missing UTC scope");
  navigate("system");
  field("grid_source_type").value = "split";
  field("grid_source_type").dispatchEvent(new Event("change", { bubbles: true }));
  assert(el("signed-grid-fields").hidden && field("grid_entity_id").disabled && !el("split-grid-fields").hidden,
    "split mode did not reveal the directed controls");
  input(field("grid_import_entity_id"), "sensor.fixture_import");
  input(field("grid_export_entity_id"), "sensor.fixture_import");
  assert(!el("source-conflict").hidden && el("preview-submit").disabled, "split roles accepted one shared sensor");
  input(field("grid_export_entity_id"), "sensor.fixture_export");
  assert(el("source-conflict").hidden && field("grid_export_entity_id").getAttribute("aria-invalid") === "false",
    "the resolved split conflict remained visible");
  el("settings").requestSubmit();
  await waitFor(() => !el("apply").disabled, "split preview not available");
  assert(el("diff").textContent.includes("Osobny pomiar poboru i oddawania") && el("diff").textContent.includes("sensor.fixture_export"),
    "split preview omitted the topology or sensor change");
  el("apply").click();
  await waitFor(() => el("preview").hidden && !el("check-recorder").disabled, "split settings did not apply");
  assert(field("grid_source_type").value === "split" && field("grid_import_entity_id").value === "sensor.fixture_import",
    "split settings did not hydrate after apply");
  navigate("overview");
  assert(el("recorder-signals").hidden, "obsolete history survived a new configuration revision");
  assert(!el("grid-origin").hidden && el("grid-import").textContent === "0,4 kW" && el("grid-export").textContent === "3 kW",
    "split snapshot did not separate derived net, import and export");
  el("check-recorder").click();
  await waitFor(() => el("recorder-signals").textContent.includes("143 / 168")
    && el("recorder-signals").textContent.includes("0 / 168"), "Recorder did not display both directed coverage counts");
  recorderAvailable = false;
  el("check-recorder").click();
  await waitFor(() => el("recorder-status").textContent.includes("Recorder jest niedostępny")
    && el("recorder-signals").hidden, "Recorder unavailability did not replace coverage");
  recorderRequestFailed = true;
  el("check-recorder").click();
  await waitFor(() => el("recorder-status").textContent.includes("Nie udało się odczytać statystyk")
    && !el("check-recorder").disabled, "Recorder request failure disconnected the advisory panel");
  navigate("optimize");
  assert(!el("review").hidden && el("decision").textContent === "Włącz elastyczny odbiornik", "missing recommendation");
  assert(document.documentElement.scrollWidth <= innerWidth, "the current view overflows horizontally");
  assert(!calls.some(({ type }) => type.includes("/tariff/")), "tariffs fetched before opening the view");
  navigate("tariffs");
  await waitFor(() => !el("tariff-add").disabled, "empty tariff dashboard did not load");
  assert(el("tariff-quote").hidden && el("tariff-wait").textContent.includes("Skonfiguruj profil"), "unknown prices looked configured");
  el("tariff-add").click();
  input(tariffField("name"), "Taryfa testowa");
  assert(tariffField("currency").value === "PLN", "tariff currency did not use Home Assistant configuration");
  input(tariffField("import_price_mode"), "manual");
  input(tariffField("import_price_value"), "-0,80");
  input(tariffField("export_price_mode"), "entity");
  assert(!Array.from(tariffField("export_price_entity_id").options).some(({ value }) => value === "sensor.other_currency"),
    "tariff entity choices included the wrong currency");
  input(tariffField("export_price_entity_id"), "number.export_rate");
  assert(tariffField("export_price_value").disabled && tariffField("import_price_entity_id").disabled,
    "inactive tariff source inputs are still enabled");
  el("tariff-form").requestSubmit();
  await waitFor(() => !el("tariff-apply").disabled, "mixed tariff preview was unavailable");
  assert(el("tariff-diff").textContent.includes("Taryfa testowa") && el("tariff-diff").textContent.includes("number.export_rate"),
    "mixed tariff preview omitted the named profile or source");
  assert(el("tariff-quote").hidden && el("tariff-draft-quote-import_price-value").textContent.includes("-0,8"),
    "unsaved tariff was treated as active");
  el("tariff-apply").click();
  await waitFor(() => el("tariff-context").textContent.includes("Taryfa testowa") && !el("tariff-estimate").hidden,
    "tariff profile or cost estimate did not render after apply");
  assert(el("tariff-quote-export_price-source").textContent === "number.export_rate"
    && el("estimate-net").textContent === "-1,07 PLN", "active quotes or net cost lost provenance or sign");
  assert(document.documentElement.scrollWidth <= innerWidth, "the tariff view overflows horizontally");
  estimateExpired = true;
  el("refresh").click();
  await waitFor(() => el("tariff-estimate").hidden && !el("tariff-quote").hidden, "outdated grid power retained a tariff estimate");
  estimateExpired = false;
  tariffExpired = true;
  el("refresh").click();
  await waitFor(() => el("tariff-quote-export_price-status").textContent.includes("zbyt stary"), "expired tariff still appeared usable");
  assert(el("estimate-export").textContent === "—" && el("estimate-net").textContent === "—", "expired price remained in estimate");
  input(tariffField("name"), "Niezapisana taryfa");
  tariffRevision = "revision-3";
  el("refresh").click();
  await waitFor(() => el("tariff-notice").textContent.includes("Profil zmienił się"), "concurrent tariff revision was missed");
  assert(el("tariff-review").disabled && tariffField("name").value === "Niezapisana taryfa", "stale tariff edit was overwritten");
  el("tariff-reset").click();
  await waitFor(() => tariffField("name").value === "Taryfa testowa" && !el("refresh").disabled, "saved tariff was not restored");
  assert(el("tariff-schedule").hidden, "the legacy manual/entity profile acquired an implicit schedule");
  tariffExpired = false;
  el("tariff-window-add").click();
  assert(tariffField("time_zone").value === "Europe/Warsaw", "calendar did not default to the Home Assistant time zone");
  input(tariffField("time_zone"), "Europe/Prague");
  input(tariffField("rule_name"), "Wieczór");
  for (const [day, value] of [...root.querySelectorAll("[data-weekday]")].entries()) {
    if (![0, 2].includes(day)) value.click();
  }
  input(tariffField("rule_start"), "18:00");
  input(tariffField("rule_end"), "17:59");
  input(tariffField("rule_effective_from"), "2026-10-25");
  input(tariffField("rule_effective_until"), "2026-12-31");
  input(tariffField("rule_import_price_mode"), "entity");
  input(tariffField("rule_import_price_entity_id"), "sensor.scheduled_rate");
  input(tariffField("rule_export_price_mode"), "manual");
  input(tariffField("rule_export_price_value"), "0,44");
  const previewRequests = calls.filter(({ type }) => type === "effihavex_ai/tariff/preview").length;
  el("tariff-form").requestSubmit();
  assert(el("tariff-notice").textContent.includes("przedział czasowy")
    && calls.filter(({ type }) => type === "effihavex_ai/tariff/preview").length === previewRequests,
    "an overnight calendar period passed local validation");
  input(tariffField("rule_end"), "24:00");
  el("tariff-form").requestSubmit();
  await waitFor(() => !el("tariff-apply").disabled, "calendar preview was unavailable");
  assert(el("tariff-diff").textContent.includes("18:00–24:00") && el("tariff-draft-schedule-active").textContent === "Wieczór"
    && el("tariff-draft-quote-import_price-source").textContent.includes("sensor.scheduled_rate"),
    "calendar preview omitted the schedule or source");
  assert(el("tariff-schedule").hidden, "unsaved calendar window appeared active");
  el("tariff-apply").click();
  await waitFor(() => el("tariff-schedule-active").textContent === "Wieczór", "calendar did not activate after apply");
  assert(el("tariff-schedule-zone").textContent === "Europe/Prague" && el("tariff-schedule-next").dateTime
    && el("tariff-estimate-help").textContent.includes("20 min.") && el("tariff-quote-export_price-value").textContent.includes("0,44"),
    "active tariff calendar or shortened estimate was not presented");
  scheduleChangeAt = Date.now() + 150;
  el("refresh").click();
  await waitFor(() => el("tariff-schedule-active").textContent === "Stawki podstawowe",
    "the panel did not refresh when the scheduled boundary was reached");
  assert(el("tariff-quote-import_price-value").textContent.includes("-0,8")
    && el("tariff-quote-import_price-source").textContent === "Ręcznie",
    "base rate did not return after the scheduled window ended");
  assert(!calls.some(({ type }) => type.endsWith("/forecast")), "price windows queried before explicit request");
  el("tariff-plan-load").click();
  await waitFor(() => el("tariff-plan-list").childElementCount === 8, "forward price windows were not displayed");
  assert(el("tariff-plan-list").textContent.includes("Brak potwierdzonego okresu")
    && el("tariff-plan-status").textContent.includes("Brak stawek"), "unknown entity prices looked available");
  el("tariff-plan-next").click();
  assert(el("tariff-plan-list").childElementCount === 1 && el("tariff-plan-next").disabled, "price windows were not paged");
  navigate("optimize");
  el("manual").click();
  await waitFor(() => !el("evaluate").disabled && el("log").textContent.includes("ręczne wykonanie"), "manual audit was not displayed");
  if (capture && capture !== "timeline") {
    el("theme").value = "light";
    el("theme").dispatchEvent(new Event("change"));
    return;
  }
  el("evaluate").click();
  assert(releaseEvaluation && !el("safety-toggle").disabled, "an in-flight evaluation blocked the software stop");
  el("safety-toggle").click();
  await waitFor(() => !el("safety-toggle").disabled && el("safety-label").textContent.includes("wstrzymane"), "suspend did not update safety");
  releaseEvaluation();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert(el("safety-label").textContent.includes("wstrzymane"), "an obsolete evaluation overrode the stop");
  el("safety-toggle").click();
  await waitFor(() => el("safety-label").textContent === "Wyłącznie rekomendacje", "resume did not restore safety status");
  navigate("data-quality");
  assert(el("monitoring-role-list").hidden && el("monitoring-state").textContent.includes("Ta wersja integracji"),
    "legacy dashboard appeared to provide current reading quality");

  const observed = new Date(Date.now() - 10).toISOString();
  const reading = (value, validUntil = expires(), unit = "kW") => ({
    status: "ready", value, unit, observed_at: observed, valid_until: validUntil,
  });
  const measuredGrid = (import_kw, export_kw, validUntil = expires()) =>
    ({ import_kw, export_kw, net_kw: import_kw - export_kw, observed_at: observed, valid_until: validUntil });
  dashboard = { ...dashboard, mode: "monitor", settings: { ...dashboard.settings, enabled: false, grid_source_type: "signed" },
    recommendation: null, monitoring: {
      schema_version: 1, status: "ready", grid_source_type: "signed", issues: [],
      roles: { grid_power: reading(1.5) }, grid: measuredGrid(1.5, 0),
    } };
  navigate("overview");
  el("refresh").click();
  await waitFor(() => el("grid").textContent === "1,5 kW", "Monitor lost signed live measurements without a recommendation");
  assert(el("inputs-heading").textContent === "Bieżące pomiary" && el("grid-observed").dateTime === observed
    && el("legacy-reading-time").hidden, "live readings used an evaluation time");
  navigate("energy-flow");
  assert(!el("grid-export-metric").hidden && el("grid-export").textContent === "0 kW"
    && !el("grid-export-origin").hidden, "signed energy flow did not identify a derived zero");

  const short = new Date(Date.now() + 180).toISOString();
  dashboard = { ...dashboard, stopped: true, settings: { ...dashboard.settings, strategy: "battery", grid_source_type: "split" },
    monitoring: {
      schema_version: 1, status: "partial", grid_source_type: "split", grid: measuredGrid(0, 2.4, short),
      roles: {
        grid_import: reading(0), grid_export: reading(2.4, short), battery_power: reading(-1),
        soc: { status: "unavailable", value: null, unit: "%", observed_at: observed, valid_until: null },
      },
      issues: [{ code: "invalid_measurement", signal: "soc" }],
    } };
  el("refresh").click();
  await waitFor(() => el("grid-export").textContent === "2,4 kW" && el("safety-label").textContent.includes("wstrzymane"),
    "stopping recommendations hid valid monitoring values");
  assert(el("grid").textContent === "2,4 kW" && el("grid-import").textContent === "0 kW"
    && !el("grid-origin").hidden && el("grid-export-origin").hidden && el("soc-metric").hidden,
  "split data was represented as signed, missing, or fabricated");
  navigate("data-quality");
  assert(el("monitoring-roles").rows.length === 4 && el("monitoring-issues").textContent.includes("Naładowanie")
    && el("monitoring-roles").rows[1].cells[3].querySelector("time").dateTime === short,
  "role-specific quality, validity, or shared issues are missing");
  assert(document.documentElement.scrollWidth <= innerWidth, "the current data quality view overflows horizontally");
  const callsBeforeExpiry = calls.length;
  await waitFor(() => el("monitoring-roles").rows[1]?.cells[1].dataset.status === "stale", "the role did not expire locally");
  assert(calls.length === callsBeforeExpiry && el("monitoring-issues").textContent.includes("starszy"),
    "expiry needed a dashboard refresh or omitted its reason");
  navigate("energy-flow");
  assert(el("grid").textContent === "—" && el("grid-direction").textContent.includes("Brak pary")
    && el("grid-export").textContent === "—" && el("grid-export-observed").hidden
    && el("grid-import").textContent === "0 kW" && el("battery").textContent === "1 kW",
  "stale values survived reopening or invalidated an independent reading");

  dashboard = { ...dashboard, monitoring: { ...dashboard.monitoring, grid: null, roles: {
    grid_import: reading(0), grid_export: { status: "missing", value: null, unit: "kW", observed_at: null, valid_until: null },
  }, issues: [{ code: "missing_measurement", signal: "grid_export" }] } };
  el("refresh").click();
  await waitFor(() => el("battery-metric").hidden && !el("refresh").disabled, "partial monitoring did not refresh");
  assert(el("grid").textContent === "—" && el("grid-import").textContent === "0 kW" && el("grid-export").textContent === "—",
    "a missing directional source looked like measured zero");
  assert(calls.filter(({ type }) => type === "effihavex_ai/advisory/configure").length === 2
    && calls.filter(({ type }) => type === "effihavex_ai/tariff/configure").length === 2, "unexpected configuration writes");
  navigate("strategy-studio");
  assert(el("timeline-run").disabled && el("timeline-status").textContent.includes("wstrzymane"),
    "comparison available while safety stop is active");
  input(el("timeline-power"), "1");
  assert(el("timeline-run").disabled, "editing after stop re-enabled comparisons");
  el("safety-toggle").click();
  await waitFor(() => !el("timeline-run").disabled, "comparison unavailable after resume");
  assert(el("view-unavailable").hidden && !el("view-strategy-studio").hidden
    && el("timeline-power").value === "1" && el("timeline-duration").value === "1" && el("timeline-horizon").value === "24",
  "incorrect strategy studio view or defaults");
  input(el("timeline-power"), "1,25");
  input(el("timeline-horizon"), "4");
  input(el("timeline-duration"), "5");
  el("timeline-run").click();
  assert(el("timeline-status").textContent.includes("pełne godziny") && !calls.some(({ type }) => type.includes("/timeline/")),
    "comparison sent automatically or for an invalid duration");
  input(el("timeline-duration"), "1");
  const nativeNow = Date.now;
  Date.now = () => firstSlot - 300_000;
  el("timeline-run").click();
  await waitFor(() => !el("timeline-report").hidden, "no cost comparison");
  const slots = el("timeline-rows").rows;
  assert(slots.length === 4 && slots[1].classList.contains("timeline-best") && slots[0].textContent.includes("02:00 GMT+2")
    && slots[0].textContent.includes("02:00 GMT+1") && el("timeline-heading").textContent.includes("02:00 GMT+1"),
  "missed earliest best slot or repeated local hour");
  assert(el("timeline-status").textContent.includes("3 z 4") && el("timeline-cost").textContent.includes("-0,30 PLN")
    && el("timeline-energy").textContent.includes("PV 0,75 kWh") && el("timeline-savings").textContent.includes("1,55 PLN")
    && slots[2].textContent.includes("Brak ceny sprzedaży") && slots[3].textContent.includes("0,00 PLN")
    && el("timeline-info").textContent.includes("Europe/Warsaw") && el("timeline-info").textContent.includes("Dom"),
  "wrong local price, savings, split, coverage, profile or gap reason");
  assert(document.documentElement.scrollWidth <= innerWidth && el("timeline-table").clientWidth <= el("timeline-table").parentElement.clientWidth,
    "cost comparison overflows the browser");
  if (capture === "timeline") {
    el("theme").value = "light";
    el("theme").dispatchEvent(new Event("change"));
    Date.now = nativeNow;
    return;
  }
  input(el("timeline-power"), "1.25");
  assert(el("timeline-report").hidden && slots.length === 0, "a draft edit left an obsolete comparison visible");
  timelineScenario = "first-gap";
  el("timeline-run").click();
  await waitFor(() => el("timeline-savings").textContent.includes("Nie można"), "fabricated savings against a missing first slot");
  timelineScenario = "gaps";
  el("timeline-run").click();
  await waitFor(() => slots.length === 4 && el("timeline-winner").hidden, "comparison without any priced slots showed a winner");
  assert(slots[0].textContent.includes("Brak prognozy"), "missing gap reason");
  timelineScenario = "sources";
  el("timeline-run").click();
  await waitFor(() => el("timeline-status").textContent.includes("dwa źródła"), "missing guidance when sources are unavailable");
  timelineScenario = "stale";
  el("timeline-run").click();
  await waitFor(() => el("timeline-status").textContent.includes("zmieniły"), "obsolete comparison was not discarded");
  timelineScenario = "pending";
  el("timeline-run").click();
  await waitFor(() => finishTimeline, "comparison request not sent");
  navigate("overview");
  navigate("strategy-studio");
  finishTimeline(timelineResponse());
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert(el("timeline-report").hidden && slots.length === 0, "comparison returned after leaving the view");
  finishTimeline = null;
  el("timeline-run").click();
  await waitFor(() => finishTimeline, "second comparison request not sent");
  el("safety-toggle").click();
  await waitFor(() => el("safety-label").textContent.includes("wstrzymane"), "stop blocked by a comparison");
  finishTimeline(timelineResponse());
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert(el("timeline-report").hidden && el("timeline-run").disabled, "a late reply overrode the safety stop");
  el("safety-toggle").click();
  await waitFor(() => !el("timeline-run").disabled, "comparison did not recover from stop");
  timelineScenario = "expiry";
  const started = performance.now();
  Date.now = () => firstSlot - 170 + performance.now() - started;
  el("timeline-run").click();
  await waitFor(() => !el("timeline-report").hidden, "no current comparison before expiry");
  await waitFor(() => el("timeline-status").textContent.includes("wygasł"), "timeline result did not expire locally");
  assert(el("timeline-report").hidden && slots.length === 0, "expired comparison survived");
  Date.now = () => firstSlot - 300_000;
  el("plan-many").click();
  const planForm = el("plan-form"), loads = el("plan-loads").children;
  assert(el("plan-single").hidden && !el("plan-advanced").hidden && loads.length === 1,
    "advanced load editor is missing");
  el("plan-run").click();
  assert(!calls.some(({ type }) => type.endsWith("/timeline/plan")) && el("plan-status").textContent.includes("Sprawdź"),
    "unconfirmed electrical limits were submitted");
  for (const [field, value] of Object.entries({ objective: "balanced", step_minutes: "30", horizon_hours: "4",
    max_load_kw: "6,5", import_limit_kw: "4", export_limit_kw: "3", weight_pv: "8" })) input(planForm.elements[field], value);
  assert(!el("plan-weights").hidden, "balanced settings are hidden");
  el("plan-add").click();
  el("plan-add").click();
  loads[2].querySelector("[data-remove]").click();
  assert(loads.length === 2, "failed to add and remove a load");
  for (const [i, row] of Array.from(loads).entries()) {
    input(row.querySelector('[name="name"]'), i ? "Pump" : "<em>Load</em>");
    input(row.elements.rated_kw, "2");
    input(row.elements.power_kw, i ? "1" : "1,5");
  }
  loads[1].elements.interruptible.click();
  assert(!loads[1].querySelector("[data-breaks]").hidden, "interruptible constraints inaccessible");
  input(loads[1].elements.forbidden, "30-60");
  timelineScenario = "ready";
  el("plan-run").click();
  const planReport = el("plan-report");
  await waitFor(() => !planReport.hidden, "multi-load schedule did not load");
  assert(planReport.querySelectorAll(".plan-rail span").length === 3 && !planReport.querySelector("em")
    && planReport.textContent.includes("<em>Load</em>") && planReport.textContent.includes("02:00 GMT+2")
    && planReport.textContent.includes("02:00 GMT+1") && planReport.textContent.includes("0,25 PLN")
    && planReport.querySelectorAll("tbody tr").length === 2, "load plan rendering failed");
  assert(document.documentElement.scrollWidth <= innerWidth, "multi-load layout overflows");
  timelineScenario = "unverified";
  el("plan-run").click();
  await waitFor(() => el("plan-status").textContent.includes("ukryty"), "unverified result was accepted");
  assert(planReport.hidden, "unverified runs displayed");
  timelineScenario = "fallback";
  el("plan-run").click();
  await waitFor(() => !planReport.hidden && el("plan-status").textContent.includes("Upłynął"), "fallback missing");
  timelineScenario = "pending";
  finishTimeline = null;
  el("plan-run").click();
  await waitFor(() => finishTimeline, "advanced comparison was not sent");
  input(loads[1].elements.power_kw, "0,8");
  finishTimeline();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert(planReport.hidden, "late reply survived an advanced form edit");
  el("plan-simple").click();
  assert(!el("plan-single").hidden && el("timeline-power").value === "1.25", "single-load draft lost");
  Date.now = nativeNow;
  assert(!calls.some(({ type }) => type.includes("/forecast/")), "forecast called before opening its view");
  navigate("forecasts");
  await waitFor(() => !el("forecast-fields").disabled, "forecast dashboard missing");
  assert(!el("view-forecasts").hidden && el("view-unavailable").hidden && el("forecast-run").disabled
    && el("forecast-status").textContent.includes("zapisz"), "unsaved sources could trigger forecasts");
  input(el("forecast-pv"), "sensor.fixture_pv");
  input(el("forecast-base_load"), "sensor.fixture_pv");
  assert(el("forecast-save").disabled && el("forecast-status").textContent.includes("osobny"),
    "duplicate forecast sources were not blocked");
  input(el("forecast-base_load"), "sensor.fixture_base_load");
  assert(el("forecast-run").disabled && !el("forecast-save").disabled, "new draft was mistaken for a saved mapping");
  navigate("overview");
  navigate("forecasts");
  assert(el("forecast-base_load").value === "sensor.fixture_base_load", "unsaved forecast settings lost on navigation");
  el("forecast-save").click();
  await waitFor(() => !el("forecast-run").disabled, "forecast configuration not applied");
  assert(forecastSettings.pv_entity_id === "sensor.fixture_pv" && forecastSettings.base_load_entity_id === "sensor.fixture_base_load"
    && !calls.some(({ type }) => type.endsWith("forecast/generate")), "unrequested forecast or wrong source mapping");
  el("forecast-run").click();
  await waitFor(() => !el("forecast-report").hidden, "forecast missing");
  const summaries = el("forecast-summaries");
  const rows = el("forecast-rows").rows;
  assert(summaries.querySelectorAll(".forecast-plot span").length === 48 && summaries.querySelectorAll(".gap").length === 1
    && summaries.textContent.includes("140 z 336") && el("forecast-issued").dateTime === "2026-12-17T11:30:00.123Z",
  "forecast history, issue time or forecast gaps were misreported");
  assert(el("forecast-columns").textContent.includes("Europe/Warsaw") && el("forecast-issued").textContent.includes("12:30")
    && summaries.querySelector(".forecast-scale time").textContent.includes("13:00")
    && rows[0].cells[0].textContent.includes("13:00"), "forecast times ignored Home Assistant time zone");
  assert(summaries.firstElementChild.textContent.includes("Średni błąd bezwzględny 0,15 kW · 5 godz.")
    && !summaries.lastElementChild.textContent.includes("Średni błąd"), "forecast accuracy was missing or fabricated");
  assert(rows.length === 6 && rows[0].cells[1].textContent.includes("3,25 kW")
    && rows[0].cells[2].textContent.includes("Ostatni odczyt godzinowy") && rows[1].cells[1].textContent === "Brak prognozy"
    && rows[4].cells[1].textContent.includes("0 kW"), "forecast hourly method, zero or unknown handling is wrong");
  assert(document.documentElement.scrollWidth <= innerWidth, "forecast report overflows the browser");
  for (let page = 0; page < 3; page++) el("forecast-next").click();
  assert(el("forecast-next").disabled && rows[5].querySelector("time").dateTime === "2026-12-18T11:00:00.000Z",
    "final forecast intervals missing");
  el("forecast-previous").click();
  assert(!el("forecast-next").disabled, "backward forecast paging unavailable");
  forecastFailure = "fold";
  el("forecast-run").click();
  await waitFor(() => rows[0]?.cells[0].textContent.includes("02:00 GMT+2"), "first Warsaw 02:00 not shown");
  assert(rows[1].cells[0].textContent.includes("02:00 GMT+1") && rows[0].cells[0].textContent.includes("02:00 GMT+1")
    && summaries.querySelector(".forecast-scale time").textContent.includes("02:00 GMT+2"),
  "distinct autumn transition hours merged in the forecast");
  hass.config.time_zone = "invalid-zone";
  el("forecast-run").click();
  await waitFor(() => el("forecast-zone").textContent === "UTC" && rows[0]?.cells[0].textContent.includes("00:00"),
    "invalid HA time zone did not fall back to UTC");
  hass.config.time_zone = "Europe/Warsaw";
  input(el("forecast-pv"), "");
  assert(el("forecast-report").hidden && el("forecast-run").disabled, "old report survived a source draft edit");
  input(el("forecast-pv"), "sensor.fixture_pv");
  forecastFailure = "missing";
  el("forecast-run").click();
  await waitFor(() => summaries.textContent.includes("Za mało") && summaries.textContent.includes("Brak zgodnego"),
    "incomplete sources have no readiness explanation");
  assert(el("forecast-details").hidden && rows.length === 0, "missing history produced forecast rows");
  forecastFailure = "stale";
  el("forecast-run").click();
  await waitFor(() => el("forecast-status").textContent.includes("zmieniły"), "stale forecast configuration ignored");
  assert(el("forecast-report").hidden && el("forecast-run").disabled, "stale forecast was usable");
  el("refresh").click();
  await waitFor(() => !el("forecast-run").disabled, "stale mapping did not recover");
  assert(calls.filter(({ type }) => type.endsWith("forecast/configure")).length === 1,
    "implicit forecast configuration writes");
  forecastFailure = "bad-revision";
  el("forecast-run").click();
  await waitFor(() => el("forecast-status").textContent.includes("Nie udało"), "forecast revision mismatch accepted");
  assert(el("forecast-report").hidden, "mismatched forecast was displayed");
  forecastFailure = "unauthorized";
  el("forecast-run").click();
  await waitFor(() => el("forecast-fields").disabled && !el("refresh").disabled, "authorization error not handled");
  assert(!el("forecast-pv").value && el("forecast-report").hidden, "forecast sources survived access denial");
  el("refresh").click();
  await waitFor(() => !el("forecast-run").disabled, "forecast access did not recover");
  forecastFailure = "pending";
  el("forecast-run").click();
  await waitFor(() => finishForecast, "missing in-progress forecast request");
  navigate("strategy-studio");
  timelineScenario = "pending";
  finishTimeline = null;
  el("timeline-run").click();
  await waitFor(() => finishTimeline, "no comparison in progress at authorization change");
  panel.hass = hass;
  finishTimeline(timelineResponse());
  finishForecast(forecastResponse());
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert(el("timeline-report").hidden && !el("timeline-rows").childElementCount && el("timeline-run").disabled,
    "comparison survived loss of admin access");
  assert(el("forecast-report").hidden && el("forecast-rows").childElementCount === 0
    && el("forecast-pv").options.length === 0, "forecast data survived loss of admin access");
  assert(panel._exportableReport() === null && el("content").hidden && el("monitoring-roles").rows.length === 0
    && !el("grid-import").textContent, "diagnostics or readings survived loss of admin access");
  panel.remove();
}

// Mirrors the native HA loader's module script and tag registration protocol.
async function loadPanelRevision(version) {
  const panel = {
    component_name: "custom",
    url_path: "effihavex-ai",
    config: { _panel_custom: {
      name: "effihavex-advisory-panel-" + version,
      module_url: "/panel/advisory-panel.js?v=" + version,
      embed_iframe: false,
    } },
  };
  const { name, module_url: url } = panel.config._panel_custom;
  await new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.type = "module";
    script.src = url;
    script.onload = resolve;
    script.onerror = () => reject(new Error("Panel module load failed"));
    document.head.append(script);
  });
  if (!customElements.get(name)) throw new Error("Panel module did not define the native registered element");
  return panel;
}

const fixture = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <style>body{margin:0} iframe{display:block;width:320px;height:660px;border:0}</style>
  <body data-result="pending">
  <script type="module">
    const mobile = location.pathname === "/mobile";
    const capture = location.pathname === "/screenshot" && (${captureView === "timeline"} ? "timeline" : "optimize");
    const run = ${exercise.toString()};
    const loadRevision = ${loadPanelRevision.toString()};
    try {
      const legacy = "effihavex-advisory-panel";
      const LegacyPanel = class extends HTMLElement {};
      customElements.define(legacy, LegacyPanel);
      const previous = await loadRevision("aaaaaaaaaaaa");
      const registration = await loadRevision("bbbbbbbbbbbb");
      if (customElements.get(legacy) !== LegacyPanel
          || customElements.get(previous.config._panel_custom.name) ===
             customElements.get(registration.config._panel_custom.name)) {
        throw new Error("A same-document upgrade reused the earlier panel registration");
      }
      await run(mobile, capture, registration);
      if (capture) document.body.dataset.result = "passed";
      else if (mobile) parent.postMessage({ result:"passed" }, location.origin);
      else {
        const mobileResult = new Promise((resolve, reject) => {
          window.addEventListener("message", (event) => {
            if (event.origin !== location.origin) return;
            if (event.data.result === "passed") resolve();
            else reject(new Error(event.data.message));
          });
        });
        const frame = document.createElement("iframe");
        frame.src = "/mobile";
        document.body.append(frame);
        await mobileResult;
        document.body.dataset.result = "passed";
      }
    } catch (error) {
      if (mobile) parent.postMessage({ result:"failed", message: error.message }, location.origin);
      document.body.dataset.result = "failed";
      const details = document.createElement("pre");
      details.textContent = error.message;
      document.body.append(details);
    }
  </script>
  </body>`;

const requests = new Set();
const server = createServer((request, response) => {
  const path = new URL(request.url, "http://127.0.0.1").pathname;
  requests.add(path);
  if (files.has(path)) {
    response.writeHead(200, { "Content-Type": path.endsWith(".js") ? "text/javascript" : "text/css" });
    response.end(files.get(path));
  } else if (path === "/" || path === "/mobile" || path === "/screenshot") {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8",
      "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'" });
    response.end(fixture);
  } else response.writeHead(404).end();
});

const temporaryDirectory = await realpath(tmpdir());
const profilePrefix = "ehx-panel-smoke-";
const profile = await mkdtemp(join(temporaryDirectory, profilePrefix));
try {
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const { stdout } = await promisify(execFile)(browser, [
    "--headless=new", "--disable-gpu", "--disable-background-networking", "--no-first-run",
    "--no-default-browser-check", `--user-data-dir=${profile}`, "--window-size=1360,900",
    "--virtual-time-budget=8000", "--dump-dom", `http://127.0.0.1:${server.address().port}/`,
  ], { windowsHide: true, timeout: 35_000, maxBuffer: 2_000_000 });
  assert.ok(/data-result="passed"/.test(stdout), stdout.match(/<pre>.*?<\/pre>/s)?.[0] ?? "Browser workflow did not complete");
  for (const asset of files.keys()) assert.ok(requests.has(asset), `Missing same-origin asset ${asset}`);
  assert.ok(requests.has("/mobile"), "Missing mobile browser fixture");
  console.log("Chromium native-style upgrade, desktop and 320 px mobile panel workflows passed");
  if (screenshot) {
    await promisify(execFile)(browser, [
      "--headless=new", "--disable-gpu", "--disable-background-networking", "--no-first-run",
      "--no-default-browser-check", `--user-data-dir=${profile}`, "--window-size=1360,900",
      "--virtual-time-budget=8000", `--screenshot=${screenshot}`, `http://127.0.0.1:${server.address().port}/screenshot`,
    ], { windowsHide: true, timeout: 35_000 });
    const captured = await readFile(screenshot);
    assert.ok(captured.length > 10_000 && captured.subarray(1, 4).toString() === "PNG");
  }
} finally {
  server.close();
  const resolvedProfile = await realpath(profile);
  if (relative(temporaryDirectory, dirname(resolvedProfile)) === "" && basename(resolvedProfile).startsWith(profilePrefix)) {
    await rm(resolvedProfile, { recursive: true, force: true, maxRetries: 3 });
  }
}
