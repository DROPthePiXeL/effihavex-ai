// Zero-build native ESM 6-view Ingress UI for EffiHavex AI HAOS Add-on (L0 read-only).
// Uses strictly relative ./api/... URLs compatible with Home Assistant Ingress.

import {
  formatLocalTime,
  formatNumber as fmt,
  formatSigned as fmtSigned,
  getLang,
  initI18n,
  pluralDuplicates,
  setLang,
  t,
} from "./i18n.js";

import { renderDashboard, renderShell } from "./dashboard.js";
import { renderHome } from "./home.js";
import { renderRates } from "./rates.js";
import { renderOutlook } from "./outlook.js";
import { renderInsights } from "./insights.js";
import { renderAdvancedRates } from "./advanced_rates.js";
import { renderMedia } from "./media.js";
import { renderLearning } from "./learning.js";
import { renderResources } from "./resources.js";
import { renderPlanner } from "./planner.js";

const $ = (id) => document.getElementById(id);
const VIEWS = ["overview", "home", "media", "insights", "costs", "forecasts", "sources", "autonomy", "settings"];

let _activeView = "overview";
let _latestSummary = null;
let _latestSettings = null;
let _latestHistory = [];

function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== "") node.textContent = text;
  return node;
}

function mkSvg(tag, attrs = {}) {
  const ns = "http://www.w3.org/2000/svg";
  const node = document.createElementNS(ns, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
}

function niceAxisStep(maxVal) {
  const candidates = [0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 50.0];
  for (const step of candidates) {
    const ticks = Math.ceil(maxVal / step);
    if (ticks <= 6 && ticks >= 2) return { step, top: ticks * step };
  }
  const fallbackStep = Math.max(1, Math.ceil(maxVal / 5));
  return { step: fallbackStep, top: fallbackStep * 5 };
}

function zoneLabel(zoneCode) {
  if (zoneCode === "peak") return t("costs.zone_peak");
  if (zoneCode === "off_peak") return t("costs.zone_off_peak");
  return t("costs.zone_flat");
}

function statusLabel(code) {
  const map = {
    ok: "status.ok",
    healthy: "status.ok",
    warning: "status.warning",
    degraded: "status.warning",
    error: "status.error",
    fault: "status.error",
    duplicate: "status.duplicate",
    unconfigured: "status.unconfigured",
  };
  return t(map[code] || "status.unconfigured");
}

function statusClass(code) {
  if (code === "ok" || code === "healthy") return "good";
  if (code === "warning" || code === "degraded") return "warn";
  if (code === "error" || code === "fault") return "bad";
  return "muted";
}

function sourceNote(quality) {
  if (quality?.note_code) {
    return t(`note.${quality.note_code}`, quality.note_params || {});
  }
  return quality?.note || "";
}

function applyStaticLabels() {
  for (const item of document.querySelectorAll("[data-label]")) item.textContent = t(item.dataset.label);
  $("brand-subtitle").textContent = t("app.brand_subtitle");
  $("safety-badge").textContent = t("app.safety_l0");
  $("refresh-btn").textContent = t("app.refresh");
  $("demo-banner-title").textContent = t("app.demo_banner_title");
  $("demo-banner-body").textContent = t("app.demo_banner_body");
  $("main-nav").setAttribute("aria-label", t("nav.label"));

  for (const v of VIEWS) {
    const btn = $(`nav-${v}`);
    if (btn) btn.textContent = t(`nav.${v}`);
  }
  renderShell(getLang(), _latestSettings?.home?.name, _latestSettings?.addon_version || _latestSummary?.addon_version);
  $("view-heading").textContent = t(`nav.${_activeView}`);

  const curLang = getLang();
  for (const l of ["pl", "en"]) {
    $(`quick-lang-${l}`).classList.toggle("active", curLang === l);
    $(`settings-lang-${l}`).classList.toggle("active", curLang === l);
  }

  $("overview-chart-title").textContent = t("overview.chart_title");
  $("overview-sources-title").textContent = t("overview.sources_title");
  $("goto-sources-btn").textContent = t("overview.sources_open_btn");

  $("costs-kpi-projected-lbl").textContent = t("costs.kpi_projected");
  $("costs-kpi-variable-lbl").textContent = t("costs.kpi_variable");
  $("costs-kpi-fixed-lbl").textContent = t("costs.kpi_fixed");
  $("costs-kpi-export-lbl").textContent = t("costs.kpi_export_credit");
  $("costs-kpi-mtd-lbl").textContent = t("costs.kpi_mtd");
  $("costs-zones-title").textContent = t("costs.zones_title");
  $("costs-col-zone").textContent = t("costs.col_zone");
  $("costs-col-kwh").textContent = t("costs.col_kwh");
  $("costs-col-share").textContent = t("costs.col_share");
  $("costs-highlights-note").textContent = t("costs.highlights_note");
  $("costs-cheapest-title").textContent = t("costs.cheapest_title");
  $("costs-expensive-title").textContent = t("costs.expensive_title");
  $("costs-tomorrow-table-title").textContent = t("costs.tomorrow_table_title");
  $("costs-tcol-hour").textContent = t("costs.col_hour");
  $("costs-tcol-zone").textContent = t("costs.col_zone");

  $("forecasts-eval-title").textContent = t("forecasts.eval_title");
  $("fcol-horizon").textContent = t("forecasts.col_horizon");
  $("fcol-samples").textContent = t("forecasts.col_samples");
  $("fcol-wape-model").textContent = t("forecasts.col_wape_model");
  $("fcol-wape-base").textContent = t("forecasts.col_wape_base");
  $("fcol-delta").textContent = t("forecasts.col_delta_pp");
  $("fcol-mae").textContent = t("forecasts.col_mae");
  $("fcol-rmse").textContent = t("forecasts.col_rmse");
  $("fcol-mbe").textContent = t("forecasts.col_mbe");
  $("fcol-bias-pct").textContent = t("forecasts.col_bias_pct");
  $("fcol-base-mbe").textContent = t("forecasts.col_base_mbe");
  $("fcol-base-bias-pct").textContent = t("forecasts.col_base_bias_pct");
  $("forecasts-diag-title").textContent = t("forecasts.diag_title");
  $("forecasts-trend-title").textContent = t("forecasts.trend_title");
  $("tcol-time").textContent = t("forecasts.trend_col_time");
  $("tcol-wape1").textContent = t("forecasts.trend_col_wape1");
  $("tcol-base1").textContent = t("forecasts.trend_col_base1");
  $("tcol-wape24").textContent = t("forecasts.trend_col_wape24");
  $("tcol-bias").textContent = t("forecasts.trend_col_bias");

  $("sources-topology-title").textContent = t("sources.topology_title");
  $("sources-topology-hint").textContent = t("sources.topology_hint");
  $("sources-table-title").textContent = t("sources.table_title");
  $("scol-entity").textContent = t("sources.col_entity");
  $("scol-role").textContent = t("sources.col_role");
  $("scol-prov").textContent = t("sources.col_provenance");
  $("scol-status").textContent = t("sources.col_status");
  $("scol-raw").textContent = t("sources.col_raw");
  $("scol-eff").textContent = t("sources.col_eff");
  $("scol-night").textContent = t("sources.col_night");
  $("scol-gaps").textContent = t("sources.col_gaps");
  $("scol-drops").textContent = t("sources.col_drops");
  $("scol-notes").textContent = t("sources.col_notes");

  $("autonomy-roadmap-title").textContent = t("autonomy.roadmap_title");
  $("autonomy-gates-title").textContent = t("autonomy.gates_title");
  $("gcol-gate").textContent = t("autonomy.col_gate");
  $("gcol-status").textContent = t("autonomy.col_status");
  $("gcol-actual").textContent = t("autonomy.col_actual");
  $("gcol-threshold").textContent = t("autonomy.col_threshold");
  $("autonomy-resources-title").textContent = t("autonomy.resources_title");

  $("settings-lang-title").textContent = t("settings.lang_title");
  $("settings-lang-desc").textContent = t("settings.lang_desc");
  $("settings-lang-pl").textContent = t("settings.lang_pl");
  $("settings-lang-en").textContent = t("settings.lang_en");
  $("settings-config-title").textContent = t("settings.config_title");
  $("settings-config-hint").textContent = t("settings.config_hint");
  $("ccol-param").textContent = t("settings.col_param");
  $("ccol-value").textContent = t("settings.col_value");
}

function setActiveView(viewId) {
  const next = VIEWS.includes(viewId) ? viewId : "overview";
  if (_activeView !== next) window.scrollTo(0, 0);
  _activeView = next;
  for (const v of VIEWS) {
    $(`view-${v}`).classList.toggle("hidden", v !== next);
    $(`nav-${v}`).classList.toggle("active", v === next);
    if (v === next) $(`nav-${v}`).setAttribute("aria-current", "page");
    else $(`nav-${v}`).removeAttribute("aria-current");
  }
  $("view-heading").textContent = t(`nav.${next}`);
  try {
    if (window.location.hash !== `#${next}`) {
      window.history.replaceState(null, "", `#${next}`);
    }
  } catch {
    // Ignore restricted history APIs inside Ingress iframes.
  }
}

function renderForecastChart(hourly, currency = "") {
  const wrap = $("forecast-chart");
  const legend = $("forecast-legend");
  wrap.replaceChildren();
  legend.replaceChildren();
  if (!Array.isArray(hourly) || !hourly.length || hourly.some(pt => !Number.isFinite(pt.p50_kwh))) {
    wrap.append(el("p", t("overview.chart_empty"), "muted"));
    return;
  }

  const w = 960;
  const h = 248;
  const padL = 56;
  const padR = 18;
  const padT = 24;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const rawMax = Math.max(0.5, ...hourly.map((pt) => Number(pt.p90_kwh ?? pt.p50_kwh ?? 0))) * 1.1;
  const { step, top } = niceAxisStep(rawMax);
  const xAt = (i) => padL + (hourly.length === 1 ? plotW / 2 : (i / (hourly.length - 1)) * plotW);
  const yAt = (v) => padT + plotH - (Math.max(0, Number(v || 0)) / top) * plotH;

  const svg = mkSvg("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("overview.chart_aria"),
  });

  const hasZones = hourly.some((pt) => pt.tariff_zone === "peak" || pt.tariff_zone === "off_peak");
  if (hasZones) {
    const slotW = hourly.length > 1 ? plotW / (hourly.length - 1) : plotW;
    hourly.forEach((pt, i) => {
      if (pt.tariff_zone !== "off_peak" && pt.tariff_zone !== "peak") return;
      const xStart = i === 0 ? padL : xAt(i) - slotW / 2;
      const xEnd = i === hourly.length - 1 ? w - padR : xAt(i) + slotW / 2;
      svg.append(mkSvg("rect", {
        x: Math.max(padL, xStart),
        y: padT,
        width: Math.max(1, Math.min(w - padR, xEnd) - Math.max(padL, xStart)),
        height: plotH,
        fill: pt.tariff_zone === "off_peak" ? "var(--ehx-success-surface)" : "var(--ehx-warning-surface)",
        opacity: 0.7,
      }));
    });
  }

  const unitLbl = mkSvg("text", {
    x: padL, y: padT - 9, "text-anchor": "start",
    fill: "var(--ehx-text-secondary)", "font-size": 11, "font-weight": 600,
  });
  unitLbl.textContent = "kWh";
  svg.append(unitLbl);

  const tickCount = Math.round(top / step);
  for (let s = 0; s <= tickCount; s++) {
    const yVal = step * s;
    const y = yAt(yVal);
    svg.append(mkSvg("line", { x1: padL, y1: y, x2: w - padR, y2: y, stroke: "var(--ehx-border)", "stroke-width": 1 }));
    const lbl = mkSvg("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: "var(--ehx-text-secondary)", "font-size": 11 });
    lbl.textContent = step < 1 ? yVal.toFixed(2).replace(/0$/, "") : yVal.toFixed(1);
    svg.append(lbl);
  }

  const bandValid = hourly.every(pt => Number.isFinite(pt.p10_kwh) && Number.isFinite(pt.p90_kwh)
    && pt.p10_kwh <= pt.p50_kwh && pt.p50_kwh <= pt.p90_kwh);
  const upperPts = hourly.map((pt, i) => `${xAt(i).toFixed(1)},${yAt(pt.p90_kwh ?? pt.p50_kwh).toFixed(1)}`);
  const lowerPts = [...hourly].reverse().map((pt, ri) => {
    const i = hourly.length - 1 - ri;
    return `${xAt(i).toFixed(1)},${yAt(pt.p10_kwh ?? pt.p50_kwh).toFixed(1)}`;
  });
  if (bandValid) svg.append(mkSvg("polygon", {
    points: [...upperPts, ...lowerPts].join(" "),
    fill: "var(--ehx-data-forecast)",
    "fill-opacity": "0.20",
  }));

  const p50Path = hourly
    .map((pt, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(pt.p50_kwh).toFixed(1)}`)
    .join(" ");
  svg.append(mkSvg("path", { d: p50Path, fill: "none", stroke: "var(--ehx-data-forecast)", "stroke-width": 2.5 }));

  hourly.forEach((pt, i) => {
    if (i % 3 === 0 || i === hourly.length - 1) {
      const lbl = mkSvg("text", { x: xAt(i), y: h - 10, "text-anchor": "middle", fill: "var(--ehx-text-secondary)", "font-size": 11 });
      lbl.textContent = pt.local_hour || "";
      svg.append(lbl);
    }
    const dot = mkSvg("circle", { cx: xAt(i), cy: yAt(pt.p50_kwh), r: 3.5, fill: "var(--ehx-data-forecast)" });
    const title = mkSvg("title");
    title.textContent = t("overview.tooltip_hour", {
      hour: pt.local_hour || "—",
      p50: fmt(pt.p50_kwh, 3),
      p10: fmt(pt.p10_kwh, 2),
      p90: fmt(pt.p90_kwh, 2),
      zone: pt.tariff_zone ? zoneLabel(pt.tariff_zone) : "—",
      rate: fmt(pt.import_rate, 2),
      cur: currency,
    });
    dot.append(title);
    svg.append(dot);
  });

  wrap.append(svg);

  const addLegend = (swatchCls, label) => {
    const item = el("span", "", "legend-item");
    item.append(el("span", "", `swatch ${swatchCls}`), el("span", label));
    legend.append(item);
  };
  addLegend("swatch-forecast", t("overview.legend_p50"));
  if (bandValid) addLegend("swatch-band", t("overview.legend_band"));
  if (hasZones) {
    addLegend("swatch-off-peak", t("overview.legend_off_peak"));
    addLegend("swatch-peak", t("overview.legend_peak"));
  }
}

function renderOverview(data) {
  const fc = data.tomorrow_forecast || {};
  const bill = data.monthly_bill || {};
  const cur = bill.currency || "";
  $("tomorrow-title").textContent = t("kpi.tomorrow_title", { date: fc.target_date || "—" });
  $("tomorrow-p50").textContent = fmt(fc.total_p50_kwh, 2, " kWh");
  $("tomorrow-band").textContent = fc.total_p50_kwh == null ? "—" : t("pilot.hourly_only");
  renderForecastChart(fc.hourly || [], cur);

  $("bill-title").textContent = t("kpi.bill_title", { month: bill.month || "—" });
  $("bill-total").textContent = fmt(bill.projected_month_bill, 2, ` ${cur}`);
  $("bill-breakdown").textContent = t("kpi.bill_breakdown", {
    mtd_kwh: fmt(bill.month_to_date_kwh, 1),
    mtd_cost: fmt(bill.month_to_date_cost, 2),
    rem_kwh: fmt(bill.remaining_predicted_kwh, 1),
    cur,
  });
  $("bill-justification").textContent = bill.projected_month_bill == null ? t("pilot." + pilotReason(data)) :
    t("kpi.bill_justification", {
      plan: bill.tariff_plan, rate: fmt(bill.import_rate, 4), var_cost: fmt(bill.variable_cost),
      fixed: fmt(bill.fixed_charge), cur,
    });
  const historical = data.yesterday_observer_check?.value_kwh == null && data.historical_observation;
  const y = historical || data.yesterday_observer_check;
  $("yesterday-title").textContent = t(historical || data.availability?.state === "stale" ? "pilot.history" : "kpi.yesterday_title");
  $("yesterday-kwh").textContent = y ? fmt(y.value_kwh, 2, " kWh") : "—";
  $("yesterday-meta").textContent = y
    ? t("kpi.yesterday_meta", {
      date: y.date || "—",
      cov: y.coverage != null ? `${Math.round(y.coverage * 100)}%` : "—",
      source: t(`source_type.${y.source_type || "default"}`),
    })
    : t("kpi.yesterday_empty");

  const ev = data.accuracy_evaluation || {};
  const hHourly = ev.horizons?.hourly || {};
  const hDaily = ev.horizons?.daily || {};
  $("wape-title").textContent = t("kpi.wape_title");
  $("wape-local").textContent = fmt(hHourly.local_model?.wape_pct, 2, "%");
  const dpp = hHourly.wape_delta_pp;
  const deltaEl = $("wape-delta");
  if (dpp !== null && dpp !== undefined) {
    deltaEl.textContent = t("kpi.wape_delta", {
      base: fmt(hHourly.week_ago_baseline?.wape_pct, 2, "%"),
      delta: fmtSigned(dpp, 2),
    });
    deltaEl.className = `kpi-sub ${dpp <= 0 ? "good" : "warn"}`;
  } else {
    deltaEl.textContent = t("kpi.wape_delta_empty");
    deltaEl.className = "kpi-sub";
  }
  const dailyWape = hDaily.local_model?.wape_pct;
  const dailyBias = hDaily.local_model?.bias_pct;
  $("wape-daily-summary").textContent = `WAPE 24 h: ${fmt(dailyWape, 2, "%")} · Bias: ${fmtSigned(dailyBias, 2, "%")}`;

  const biasWarn = $("bill-bias-warning");
  if (dailyBias !== null && dailyBias !== undefined && Math.abs(Number(dailyBias)) >= 5.0) {
    biasWarn.classList.remove("hidden");
    biasWarn.textContent = t("kpi.bill_bias_warning", { bias: fmtSigned(dailyBias, 2, "%") });
  } else {
    biasWarn.classList.add("hidden");
  }

  const sources = data.sources || [];
  const activeCount = sources.filter((s) => !s.excluded_duplicate).length;
  const dupsCount = (data.duplicate_pairs || []).length;
  let worst = data.availability?.state === "fresh" && !Object.keys(data.selection_issues || {}).length ? "ok" : "error";
  for (const s of sources) {
    if (s.excluded_duplicate) continue;
    const sc = s.quality?.status_code || "error";
    if (sc === "error") worst = "error";
    else if (sc === "warning" && worst !== "error") worst = "warning";
  }
  $("overview-sources-summary").textContent = t("overview.sources_summary", {
    active: activeCount,
    dups: dupsCount,
    status: activeCount > 0 ? statusLabel(worst) : statusLabel("unconfigured"),
  });
}

function renderCosts(data) {
  const bill = data.monthly_bill || {};
  const fc = data.tomorrow_forecast || {};
  const cur = bill.currency || "";
  const plan = _latestSettings?.tariff?.tariff_plan || bill.tariff_plan || "flat";

  $("costs-plan-title").textContent = t("costs.plan_title", { plan });
  $("costs-plan-desc").textContent = t(`costs.plan_desc_${plan}`);
  const holBox = $("costs-holidays-badge");
  const holidays = bill.holidays_in_month || [];
  if (plan === "G12w" && holidays.length > 0) {
    holBox.classList.remove("hidden");
    holBox.textContent = t("costs.holidays_badge", { dates: holidays.join(", ") });
  } else {
    holBox.classList.add("hidden");
  }

  $("costs-projected").textContent = fmt(bill.projected_month_bill, 2, ` ${cur}`);
  $("costs-variable").textContent = fmt(bill.variable_cost, 2, ` ${cur}`);
  $("costs-fixed").textContent = fmt(bill.fixed_charge, 2, ` ${cur}`);
  $("costs-export").textContent = fmt(bill.export_credit, 2, ` ${cur}`);
  $("costs-mtd").textContent = fmt(bill.month_to_date_cost, 2, ` ${cur}`);
  $("costs-kpi-remaining-lbl").textContent = t("costs.kpi_remaining", { days: bill.days_remaining ?? 0 });
  $("costs-remaining").textContent = fmt(bill.remaining_predicted_cost, 2, ` ${cur}`);

  $("costs-col-cost").textContent = t("costs.col_cost", { cur });
  $("costs-tcol-rate").textContent = t("costs.col_rate", { cur });
  $("costs-tcol-cost").textContent = t("costs.col_est_cost", { cur });

  const zones = bill.zones || {};
  const zoneBar = $("costs-zone-bar");
  const zonesBody = $("costs-zones-body");
  zoneBar.replaceChildren();
  zonesBody.replaceChildren();

  const zoneOrder = [
    ["off_peak", "zone-seg-off"],
    ["peak", "zone-seg-peak"],
    ["flat", "zone-seg-flat"],
  ];
  for (const [zKey, segCls] of zoneOrder) {
    const z = zones[zKey];
    if (!z || (Number(z.kwh || 0) === 0 && zKey !== (plan === "flat" || plan === "G11" ? "flat" : "peak"))) continue;
    const share = Math.max(0, Math.min(100, Number(z.share_pct || 0)));
    if (share > 0) {
      const seg = el("div", "", segCls);
      seg.style.width = `${share}%`;
      zoneBar.append(seg);
    }
    const tr = el("tr");
    tr.append(
      el("td", zoneLabel(zKey)),
      el("td", fmt(z.kwh, 2), "num"),
      el("td", fmt(z.cost, 2), "num"),
      el("td", fmt(z.share_pct, 1, "%"), "num"),
    );
    zonesBody.append(tr);
  }

  const eqNote = $("costs-equal-note");
  eqNote.classList.toggle("hidden", !bill.tomorrow_all_rates_equal);
  eqNote.textContent = t("costs.equal_rates_note");
  eqNote.nextElementSibling.classList.toggle("hidden", !bill.tomorrow_cheapest_hours?.length);
  eqNote.parentElement.classList.toggle("hidden", bill.tomorrow_estimated_cost == null);

  const renderHourList = (containerId, rows) => {
    const ul = $(containerId);
    ul.replaceChildren();
    if (!Array.isArray(rows) || rows.length === 0) {
      ul.append(el("li", "—", "muted"));
      return;
    }
    for (const r of rows) {
      const li = el("li");
      li.append(
        el("span", `${r.local_hour || "—"} (${zoneLabel(r.tariff_zone || "flat")})`),
        el("strong", `${fmt(r.import_rate, 2)} ${cur}/kWh · ${fmt(r.p50_kwh, 2)} kWh`),
      );
      ul.append(li);
    }
  };
  renderHourList("costs-cheapest-list", bill.tomorrow_cheapest_hours || fc.tomorrow_cheapest_hours || []);
  renderHourList("costs-expensive-list", bill.tomorrow_expensive_hours || fc.tomorrow_expensive_hours || []);

  $("costs-tomorrow-total").textContent = t("costs.tomorrow_total", {
    cost: fmt(bill.tomorrow_estimated_cost ?? fc.tomorrow_estimated_cost, 2),
    cur,
  });
  const tBody = $("costs-tomorrow-body");
  tBody.replaceChildren();
  const hourly = fc.hourly || [];
  if (hourly.length === 0) {
    const tr = el("tr");
    const td = el("td", t("overview.chart_empty"), "muted");
    td.colSpan = 5;
    tr.append(td);
    tBody.append(tr);
  } else {
    for (const pt of hourly) {
      const zCls = pt.tariff_zone === "off_peak" ? "good" : (pt.tariff_zone === "peak" ? "warn" : "");
      const tr = el("tr");
      tr.append(
        el("td", pt.local_hour || "—"),
        el("td", pt.tariff_zone ? zoneLabel(pt.tariff_zone) : "—", zCls),
        el("td", fmt(pt.p50_kwh, 3), "num"),
        el("td", fmt(pt.import_rate, 2), "num"),
        el("td", fmt(pt.estimated_cost, 4), "num"),
      );
      tBody.append(tr);
    }
  }
}

function renderTrendChart(history) {
  const wrap = $("trend-chart");
  const legend = $("trend-legend");
  wrap.replaceChildren();
  legend.replaceChildren();
  if (!Array.isArray(history) || history.length < 2 ||
      history.some(r => !Number.isFinite(r.wape_1h_pct) || !Number.isFinite(r.baseline_wape_1h_pct))) {
    legend.classList.add("hidden");
    return;
  }

  const w = 880;
  const h = 190;
  const padL = 52;
  const padR = 16;
  const padT = 18;
  const padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const vals = history.flatMap((r) => [r.wape_1h_pct, r.baseline_wape_1h_pct]);
  const { step, top } = niceAxisStep(Math.max(10, ...vals) * 1.1);
  const xAt = (i) => padL + (i / (history.length - 1)) * plotW;
  const yAt = (v) => padT + plotH - (Math.max(0, Number(v || 0)) / top) * plotH;

  const svg = mkSvg("svg", { viewBox: `0 0 ${w} ${h}`, role: "img" });
  const tickCount = Math.round(top / step);
  for (let s = 0; s <= tickCount; s++) {
    const yVal = step * s;
    const y = yAt(yVal);
    svg.append(mkSvg("line", { x1: padL, y1: y, x2: w - padR, y2: y, stroke: "var(--ehx-border)", "stroke-width": 1 }));
    const lbl = mkSvg("text", { x: padL - 6, y: y + 4, "text-anchor": "end", fill: "var(--ehx-text-secondary)", "font-size": 11 });
    lbl.textContent = `${yVal.toFixed(0)}%`;
    svg.append(lbl);
  }

  const modelPath = history.map((r, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(r.wape_1h_pct).toFixed(1)}`).join(" ");
  const basePath = history.map((r, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(r.baseline_wape_1h_pct).toFixed(1)}`).join(" ");
  svg.append(mkSvg("path", { d: basePath, fill: "none", stroke: "var(--ehx-data-forecast)", "stroke-width": 2, "stroke-dasharray": "5 4" }));
  svg.append(mkSvg("path", { d: modelPath, fill: "none", stroke: "var(--ehx-data-measured)", "stroke-width": 2.5 }));
  wrap.append(svg);

  legend.classList.remove("hidden");
  const i1 = el("span", "", "legend-item");
  i1.append(el("span", "", "swatch swatch-measured"), el("span", t("forecasts.trend_legend_model")));
  const i2 = el("span", "", "legend-item");
  i2.append(el("span", "", "swatch swatch-forecast"), el("span", t("forecasts.trend_legend_base")));
  legend.append(i1, i2);
}

function renderForecasts(data) {
  const ev = data.accuracy_evaluation || {};
  const hMap = ev.horizons || {};
  if (ev.evaluated_hours > 0) {
    const fb = ev.i168_fallback_used_hours > 0
      ? t("forecasts.eval_meta_fallback", { hours: ev.i168_fallback_used_hours })
      : "";
    $("eval-meta").textContent = t("pilot.backtest", {
      hours: ev.evaluated_hours,
      days: ev.evaluated_days,
    }) + fb;
  } else {
    const rCode = ev.reason_code;
    if (rCode === "insufficient_days") {
      $("eval-meta").textContent = t("forecasts.eval_insufficient_days", ev.reason_params || { min_days: 22 });
    } else if (rCode === "insufficient_paired_hours") {
      $("eval-meta").textContent = t("forecasts.eval_insufficient_hours", ev.reason_params || { min_hours: 24 });
    } else if (rCode === "no_import_source") {
      $("eval-meta").textContent = t("pilot." + (data.selection_issues?.import || "no_import_source"));
    } else {
      $("eval-meta").textContent = ev.reason || t("forecasts.empty_eval");
    }
  }

  const accBody = $("accuracy-body");
  accBody.replaceChildren();
  const keys = Object.keys(hMap);
  if (keys.length === 0) {
    const tr = el("tr");
    const td = el("td", t("forecasts.empty_eval"), "muted");
    td.colSpan = 11;
    tr.append(td);
    accBody.append(tr);
  } else {
    for (const k of keys) {
      const b = hMap[k];
      const lm = b.local_model || {};
      const bm = b.week_ago_baseline || {};
      const tr = el("tr");
      tr.append(
        el("td", t(`forecasts.horizon_${k}`)),
        el("td", String(lm.count ?? 0), "num"),
        el("td", fmt(lm.wape_pct, 2, "%"), "num"),
        el("td", fmt(bm.wape_pct, 2, "%"), "num"),
        el("td", b.wape_delta_pp != null ? fmtSigned(b.wape_delta_pp, 2) : "—", `num ${b.wape_delta_pp == null ? "muted" : b.wape_delta_pp <= 0 ? "good" : "warn"}`),
        el("td", fmt(lm.mae_kwh, 4), "num"),
        el("td", fmt(lm.rmse_kwh, 4), "num"),
        el("td", fmtSigned(lm.mbe_kwh ?? lm.bias_kwh, 4), "num"),
        el("td", fmtSigned(lm.bias_pct, 2, "%"), `num ${lm.bias_pct != null && Math.abs(lm.bias_pct) >= 5.0 ? "warn" : ""}`),
        el("td", fmtSigned(bm.mbe_kwh ?? bm.bias_kwh, 4), "num"),
        el("td", fmtSigned(bm.bias_pct, 2, "%"), "num"),
      );
      accBody.append(tr);
    }
  }

  const diag = $("model-diagnostics");
  diag.replaceChildren();
  const fc = data.tomorrow_forecast || {};
  const diagItems = [
    [t("forecasts.diag_bias_factor"), fmt(ev.latest_bias_factor ?? fc.bias_correction_factor, 4)],
    [t("forecasts.diag_bias_days"), String(ev.bias_correction_days_used ?? fc.bias_correction_days_used ?? 0)],
    [t("forecasts.diag_median_weight"), fmt(fc.median_blend_weight, 3)],
    [t("forecasts.diag_fallback_hours"), `${ev.i168_fallback_used_hours ?? 0} h`],
    [t("forecasts.diag_confidence"), ev.status !== "ready" ? "—" : t(ev.confidence_code === "reduced_i168_fallback" ? "forecasts.confidence_reduced" : "forecasts.confidence_normal")],
    [t("forecasts.diag_leakage"), ev.zero_future_leakage === true ? t("forecasts.yes") : t("forecasts.no")],
  ];
  for (const [k, v] of diagItems) {
    const box = el("div", "", "diag-item");
    box.append(el("div", k, "diag-k"), el("div", v, "diag-v"));
    diag.append(box);
  }

  const hist = _latestHistory.length > 0 ? _latestHistory : (data.accuracy_history || []);
  const tz = data.time_zone || "UTC";
  const trendNote = $("trend-note");
  if (hist.length === 0) {
    trendNote.textContent = t("forecasts.trend_empty");
  } else if (hist.length === 1) {
    trendNote.textContent = t("forecasts.trend_single_run");
  } else {
    trendNote.textContent = "";
  }
  renderTrendChart(hist);

  const trendBody = $("trend-body");
  trendBody.replaceChildren();
  for (const row of [...hist].reverse()) {
    const tr = el("tr");
    tr.append(
      el("td", formatLocalTime(row.evaluated_at, tz, getLang())),
      el("td", fmt(row.wape_1h_pct, 2, "%"), "num"),
      el("td", fmt(row.baseline_wape_1h_pct, 2, "%"), "num"),
      el("td", fmt(row.wape_24h_pct, 2, "%"), "num"),
      el("td", fmtSigned(row.bias_pct, 2, "%"), "num"),
    );
    trendBody.append(tr);
  }
}

function renderTopologyDiagram(topology) {
  const wrap = $("topology-diagram");
  wrap.replaceChildren();
  const nodes = topology?.nodes || [];
  const edges = topology?.edges || [];
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));

  const layout = {
    grid_import: { x: 40, y: 120 },
    pv: { x: 280, y: 20 },
    battery: { x: 520, y: 20 },
    home: { x: 280, y: 120 },
    grid_export: { x: 40, y: 220 },
    devices: { x: 520, y: 120 },
  };
  const boxW = 180;
  const boxH = 66;
  const svg = mkSvg("svg", { viewBox: "0 0 740 310", role: "img" });

  const defs = mkSvg("defs");
  const marker = mkSvg("marker", { id: "arrow-active", markerWidth: 8, markerHeight: 8, refX: 6, refY: 4, orient: "auto" });
  marker.append(mkSvg("path", { d: "M0,0 L8,4 L0,8 Z", fill: "var(--ehx-accent-primary)" }));
  const markerOff = mkSvg("marker", { id: "arrow-off", markerWidth: 8, markerHeight: 8, refX: 6, refY: 4, orient: "auto" });
  markerOff.append(mkSvg("path", { d: "M0,0 L8,4 L0,8 Z", fill: "var(--ehx-border)" }));
  defs.append(marker, markerOff);
  svg.append(defs);

  const centerOf = (id) => {
    const p = layout[id];
    return p ? { x: p.x + boxW / 2, y: p.y + boxH / 2 } : { x: 0, y: 0 };
  };
  for (const edge of edges) {
    const a = centerOf(edge.from);
    const b = centerOf(edge.to);
    svg.append(mkSvg("line", {
      x1: a.x, y1: a.y, x2: b.x, y2: b.y,
      stroke: edge.active ? "var(--ehx-accent-primary)" : "var(--ehx-border)",
      "stroke-width": edge.active ? 2.5 : 1.5,
      "stroke-dasharray": edge.active ? "" : "5 4",
      "marker-end": edge.active ? "url(#arrow-active)" : "url(#arrow-off)",
    }));
  }

  for (const id of Object.keys(layout)) {
    const pos = layout[id];
    const node = nodeMap.get(id) || { id, configured: false, status_code: "unconfigured", entities: [] };
    const isCfg = Boolean(node.configured);
    const stroke = !isCfg
      ? "var(--ehx-border)"
      : (node.status_code === "error" ? "var(--ehx-status-critical)" : (node.status_code === "warning" ? "var(--ehx-status-warning)" : "var(--ehx-status-success)"));
    const fill = isCfg ? "var(--ehx-card-background)" : "var(--ehx-page-background)";

    const g = mkSvg("g");
    g.append(mkSvg("rect", {
      x: pos.x, y: pos.y, width: boxW, height: boxH, rx: 10,
      fill, stroke, "stroke-width": isCfg ? 2 : 1.5,
      "stroke-dasharray": isCfg ? "" : "5 4",
    }));
    const dot = mkSvg("circle", { cx: pos.x + 16, cy: pos.y + 22, r: 5, fill: isCfg ? stroke : "var(--ehx-border)" });
    g.append(dot);

    const lbl = mkSvg("text", {
      x: pos.x + 28, y: pos.y + 26,
      fill: "var(--ehx-text-primary)", "font-size": 13, "font-weight": 700,
    });
    lbl.textContent = t(`sources.node_${id}`);
    g.append(lbl);

    const sub = mkSvg("text", {
      x: pos.x + 16, y: pos.y + 47,
      fill: "var(--ehx-text-secondary)", "font-size": 11,
    });
    const entCount = (node.entities || []).length;
    sub.textContent = !isCfg
      ? t("sources.node_unconfigured")
      : (entCount > 0 ? `${statusLabel(node.status_code)} · ${t("sources.node_entities_count", { count: entCount })}` : statusLabel(node.status_code));
    g.append(sub);
    svg.append(g);
  }
  wrap.append(svg);

  const uncfg = topology?.unconfigured_optional_roles || [];
  const uBox = $("unconfigured-roles-box");
  if (uncfg.length === 0) {
    uBox.textContent = t("sources.unconfigured_none");
  } else {
    uBox.textContent = `${t("sources.unconfigured_title")}: ${uncfg.map((r) => t(`role.${r}`)).join(", ")}.`;
  }
}

function sourceLabel(item) {
  if (item.provenance === "ha_energy_panel") return t("sources.prov_energy_panel");
  if (item.provenance === "ha_label") return t("sources.prov_ha_label");
  return t("sources.prov_registry");
}

function renderSources(data) {
  renderTopologyDiagram(data.topology || {});

  const dups = data.duplicate_pairs || [];
  const dupBox = $("duplicates-box");
  if (dups.length > 0) {
    dupBox.classList.remove("hidden");
    const details = dups
      .map((d) => t("sources.dup_detail", {
        dup: d.duplicate_entity,
        prim: d.primary_entity,
        diff: fmt(d.profile_diff_pct, 2),
      }))
      .join("; ");
    dupBox.textContent = t("sources.dup_banner", {
      count_label: pluralDuplicates(dups.length, getLang()),
      details,
    });
  } else {
    dupBox.classList.add("hidden");
  }

  const srcBody = $("sources-body");
  srcBody.replaceChildren();
  const sources = data.sources || [];
  if (sources.length === 0) {
    const tr = el("tr");
    const td = el("td", t("sources.empty"), "muted");
    td.colSpan = 10;
    tr.append(td);
    srcBody.append(tr);
    return;
  }

  for (const s of sources) {
    const q = s.quality || {};
    const stCode = s.excluded_duplicate ? "duplicate" : s.state === "stale" ? "stale" :
      (q.status_code || q.status || "unconfigured");
    const provLbl = sourceLabel(s);
    const dupNote = s.excluded_duplicate
      ? t("sources.dup_note", { prim: s.duplicate_of, diff: fmt(s.profile_diff_pct, 2) })
      : "";
    const tr = el("tr");
    tr.append(
      el("td", s.entity_id || "—", "entity-cell"),
      el("td", t(`role.${s.role || "device"}`)),
      el("td", provLbl),
      el("td", stCode === "stale" ? t("desk.stale") : statusLabel(stCode), s.excluded_duplicate || stCode === "stale" ? "warn" : statusClass(stCode)),
      el("td", fmt(q.raw_completeness_pct, 1, "%"), "num"),
      el("td", fmt(q.effective_completeness_pct, 1, "%"), "num"),
      el("td", `${q.natural_night_sleep_hours ?? 0} h`, "num"),
      el("td", `${q.real_gap_hours ?? 0} h`, `num ${(q.real_gap_hours ?? 0) > 0 ? "warn" : ""}`),
      el("td", String(q.counter_drop_count ?? 0), `num ${(q.counter_drop_count ?? 0) > 0 ? "bad" : ""}`),
      el("td", s.issue ? t("pilot." + s.issue) : dupNote + sourceNote(q)),
    );
    srcBody.append(tr);
  }
}

function renderAutonomy(data) {
  const auto = data.autonomy || {};
  $("autonomy-lock-summary").textContent = t("autonomy.lock_summary", {
    level: String(auto.current_level || "L0").toUpperCase(),
    ctrl: auto.control_enabled ? t("forecasts.yes") : t("forecasts.no"),
    sent: auto.sent_commands_count ?? 0,
    blocked: auto.blocked_commands_count ?? 0,
  });

  const road = $("autonomy-roadmap");
  road.replaceChildren();
  const levels = auto.levels || [
    { level: "L0", state: "active" },
    { level: "L1", state: "next_planned" },
    { level: "L2", state: "locked" },
    { level: "L3", state: "locked" },
    { level: "L4", state: "locked" },
  ];
  for (const item of levels) {
    const card = el("div", "", `roadmap-step ${item.state}`);
    card.append(
      el("div", item.level, "lvl"),
      el("div", t(`autonomy.state_${item.state}`), "lvl-state"),
      el("p", t(`autonomy.level_${item.level}_desc`)),
    );
    road.append(card);
  }

  const gBody = $("gates-body");
  gBody.replaceChildren();
  for (const gate of (auto.readiness_gates || [])) {
    const tr = el("tr");
    const fmtGateVal = (val, unit) => {
      if (val === null || val === undefined) return "—";
      if (unit === "bool") return val ? t("forecasts.yes") : t("forecasts.no");
      if (unit === "%") return `${fmt(val, 2)}%`;
      if (unit === "days") return `${fmt(val, 1)}`;
      return String(val);
    };
    tr.append(
      el("td", t(`autonomy.gate_${gate.gate_id}`)),
      el("td", t(gate.passed ? "autonomy.gate_pass" : "autonomy.gate_fail"), gate.passed ? "good" : "warn"),
      el("td", fmtGateVal(gate.actual, gate.unit), "num"),
      el("td", fmtGateVal(gate.threshold, gate.unit), "num"),
    );
    gBody.append(tr);
  }

  const res = auto.resources || {};
  const rssWrap = $("rss-meter");
  rssWrap.replaceChildren();
  const rss = res.process_rss_mb;
  const budget = data.worker?.ram_limit_mib ?? res.ram_budget_mb ?? 256;
  const peak = data.worker?.ram_limit_mib ?? res.ram_peak_budget_mb ?? 512;
  const meter = el("div", "", "meter-wrap");
  const rssTxt = rss !== null && rss !== undefined
    ? `${fmt(rss, 1)} MB / ${budget} MB`
    : t("autonomy.res_unavailable");
  meter.append(el("div", `${t("autonomy.res_rss")}: ${rssTxt}`, "kpi-label"));
  const bar = el("div", "", "meter-bar");
  const pct = rss !== null && rss !== undefined ? Math.min(100, Math.round((rss / budget) * 100)) : 0;
  const fill = el("div", "", `meter-fill ${pct >= 100 ? "bad" : (pct >= 80 ? "warn" : "")}`);
  fill.style.width = `${pct}%`;
  bar.append(fill);
  meter.append(bar, el("div", t("autonomy.res_budget_note", { normal: budget, peak }), "kpi-sub"));
  rssWrap.append(meter);

  const grid = $("resources-grid");
  grid.replaceChildren();
  const items = [
    [t("autonomy.res_threads"), String(res.compute_threads ?? 1)],
    [t("autonomy.res_sqlite"), `${fmt(res.sqlite_size_kb, 1)} KB`],
    [t("autonomy.res_cycle"), `${fmt(data.worker?.elapsed_ms ?? res.last_cycle_ms, 1)} ms`],
    [t("autonomy.res_interval"), `${res.forecast_interval_minutes ?? 30} ${t("autonomy.minutes_unit")}`],
    [t("autonomy.res_version"), data.addon_version || "—"],
  ];
  for (const [k, v] of items) {
    const box = el("div", "", "diag-item");
    box.append(el("div", k, "diag-k"), el("div", v, "diag-v"));
    grid.append(box);
  }
}

function renderSettings() {
  const settings = _latestSettings || {};
  const srcKey = settings.language_source === "user_override"
    ? "settings.lang_source_override"
    : "settings.lang_source_config";
  $("settings-lang-source").textContent = t(srcKey);

  const cfg = settings.addon_config || {};
  const body = $("settings-config-body");
  body.replaceChildren();
  const keys = [
    "operating_mode",
    "language",
    "tariff_plan",
    "tariff_currency",
    "flat_import_rate",
    "off_peak_import_rate",
    "flat_export_rate",
    "monthly_fixed_charge",
    "compute_threads",
    "forecast_interval_minutes",
    "median_blend_weight",
    "duplicate_diff_threshold_pct",
    "latitude_deg",
    "longitude_deg",
    "log_level",
  ];
  for (const k of keys) {
    const tr = el("tr");
    const val = cfg[k];
    tr.append(
      el("td", t(`settings.opt_${k}`)),
      el("td", val === null || val === undefined ? "—" : String(val)),
    );
    body.append(tr);
  }
}

function renderAll() {
  applyStaticLabels();
  renderSettings();
  if (!_latestSummary) return;

  const data = _latestSummary;
  const isDemo = Boolean(data.is_demo);
  const modeBadge = $("mode-badge");
  modeBadge.textContent = isDemo ? t("app.mode_demo") : t("app.mode_live");
  if (!isDemo && data.availability?.state !== "fresh") modeBadge.textContent = t("pilot.missing");
  modeBadge.className = `badge ${isDemo ? "badge-demo" : "badge-info"}`;
  $("demo-banner").classList.toggle("hidden", !isDemo);
  $("error-banner").classList.add("hidden");

  renderOverview(data);
  renderCosts(data);
  renderForecasts(data);
  renderSources(data);
  renderAutonomy(data);
  renderPilot(data);
  const panel = { data, prefs: _latestSettings || {}, lang: getLang(), go: setActiveView };
  renderDashboard({ ...panel, refresh: () => recalculate(), reason: t("pilot." + pilotReason(data)) });
  renderHome({ ...panel, save: home => recalculate({ home }) });
  renderRates({ ...panel, save: tariff => recalculate({ tariff }) });
  renderOutlook({ ...panel, save: weather_entity => recalculate({ weather_entity }) });
  renderInsights(panel);
  renderPlanner(panel);
  renderMedia({ ...panel, save: media => recalculate({ media }) });
  renderAdvancedRates({ ...panel, save: advanced_rates => recalculate({ advanced_rates }) });
  renderResources({ ...panel, save: resources => recalculate({ resources }) });
  renderLearning({ ...panel, save: learning => recalculate({ learning }) });

  const rb = data.resource_budget || {};
  const safety = data.safety || {};
  const tz = data.time_zone || "UTC";
  const autoLvl = String(safety.effective_autonomy || "L0").toUpperCase();
  $("footer-meta").textContent = t("app.footer_meta", {
    version: _latestSettings?.addon_version || data.addon_version || "",
    time: formatLocalTime(data.generated_at, tz, getLang()),
    tz,
    threads: rb.compute_threads ?? 1,
    ram: rb.ram_target_normal_mb ?? 256,
    autonomy: autoLvl,
    dispatches: safety.physical_dispatches ?? 0,
  });
}

async function switchLanguage(lang) {
  const feedback = $("settings-lang-feedback");
  try {
    const res = await fetch("./api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: lang }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.error || `HTTP ${res.status}`);
    _latestSettings = payload;
    setLang(payload.language, { persistLocal: true });
    renderAll();
    feedback.className = "banner banner-ok banner-inline";
    feedback.textContent = t("settings.lang_saved", {
      lang: payload.language === "en" ? t("settings.lang_en") : t("settings.lang_pl"),
    });
  } catch (err) {
    feedback.className = "banner banner-err banner-inline";
    feedback.textContent = t("settings.lang_error", { msg: err.message || err });
  }
}

async function loadInitial() {
  await initI18n();
  const hashView = (window.location.hash || "").replace(/^#/, "");
  if (VIEWS.includes(hashView)) _activeView = hashView;
  applyStaticLabels();
  setActiveView(_activeView);

  try {
    const [settingsRes, summaryRes, historyRes] = await Promise.all([
      fetch("./api/settings", { cache: "no-store" }),
      fetch("./api/mvp/summary", { cache: "no-store" }),
      fetch("./api/history", { cache: "no-store" }),
    ]);
    if (settingsRes.ok) {
      _latestSettings = await settingsRes.json();
      setLang(_latestSettings.language, { persistLocal: true });
    }
    if (historyRes.ok) {
      const histPayload = await historyRes.json();
      _latestHistory = Array.isArray(histPayload.history) ? histPayload.history : [];
    }
    if (!summaryRes.ok) {
      const problem = await summaryRes.json();
      if (_latestSettings) _latestSettings.worker_error = problem.error;
      throw new Error(`HTTP ${summaryRes.status}`);
    }
    _latestSummary = await summaryRes.json();
    renderAll();
  } catch (err) {
    _latestSummary = {availability: {state: "unavailable"}};
    renderAll();
    const box = $("error-banner");
    box.classList.remove("hidden");
    box.textContent = t("app.error_load", { msg: err.message || err });
  }
}

for (const v of VIEWS) {
  $(`nav-${v}`).addEventListener("click", () => setActiveView(v));
}
$("goto-sources-btn").addEventListener("click", () => setActiveView("sources"));

for (const lang of ["pl", "en"]) {
  $(`quick-lang-${lang}`).addEventListener("click", () => switchLanguage(lang));
  $(`settings-lang-${lang}`).addEventListener("click", () => switchLanguage(lang));
}

function pilotReason(data) {
  const selection = data.selection_issues || {};
  const state = data.availability?.state;
  if (state === "stale") return "stale";
  const comparison = data.tariff_comparison;
  const prices = comparison?.rows?.find(row => row.plan === comparison.active);
  if (prices?.issue === "entity_unavailable" || prices?.issue === "missing_export_rate") return "check_price";
  if (selection.import || selection.export) return selection.import || selection.export;
  if (state !== "fresh") return state || "unavailable";
  if (data.tomorrow_forecast?.total_p50_kwh == null) return "insufficient_history";
  return data.monthly_bill?.status || "no_forecast";
}

function renderPilot(data) {
  const prefs = _latestSettings || {};
  const selected = data.primary_sources || {};
  const availability = data.availability || {};
  const state = availability.state || "unavailable";
  const reason = pilotReason(data);
  const meter = selected.import || prefs.meters?.import || t("pilot.import");
  const time = iso => formatLocalTime(iso, data.time_zone || "UTC", getLang());
  $("meter-status").textContent = t("pilot.status", { meter, state: t("pilot." + state) });
  $("meter-time").textContent = t("pilot.times", {
    last: time(availability.last_success), measured: time(availability.latest_measurement),
  });
  $("pilot-reason").textContent = t("pilot." + reason);
  const next = reason === "stale" ? "refresh" :
    ["estimated", "tariff_unconfirmed", "check_price"].includes(reason) ? "costs" :
    reason === "insufficient_history" ? "forecasts" : "meters";
  $("pilot-next").dataset.next = next;
  $("pilot-next").textContent = next === "refresh" ? t("app.refresh") :
    next === "meters" ? t("pilot.choose") : t("nav." + next);
  $("meters-current").textContent = [
    t(prefs.meters ? "pilot.selected" : "pilot.detected"),
    prefs.meters?.import || selected.import, prefs.meters?.export || selected.export,
    ...Object.values(data.selection_issues || {}).map(code => t("pilot." + code)),
  ].filter(Boolean).join(" · ");
  const list = $("meter-options");
  list.replaceChildren();
  for (const role of ["import", "export"]) {
    const select = $("grid-" + role);
    const chosen = (prefs.meters || selected)[role];
    select.replaceChildren(new Option(t(role === "import" ? "pilot.choose" : "pilot.no_export"), ""));
    const active = new Map((data.sources || []).filter(item => item.role === role).map(item => [item.entity_id, item]));
    const candidates = data.home_candidates?.filter(item =>
      item.roles.includes(role) || active.has(item.entity_id) || item.entity_id === chosen) || [...active.values()];
    for (const s of candidates) {
      const problem = s.issue || (s.excluded_duplicate || s.duplicate_of ? "duplicate" : null);
      const note = t("pilot." + (problem || s.state || "missing"));
      const label = [s.name && s.name !== s.entity_id && s.name, s.entity_id, s.unit || "—",
        sourceLabel(s), (problem || s.state === "unchecked") && note].filter(Boolean).join(" · ");
      const option = new Option(label, s.entity_id);
      option.disabled = Boolean(problem);
      option.selected = !problem && s.entity_id === chosen;
      select.add(option);
      if (!active.has(s.entity_id) && s.entity_id !== chosen) continue;
      const gaps = t("pilot.gaps", { hours: active.get(s.entity_id)?.quality?.real_gap_hours ?? "—" });
      list.append(el("li", [t("pilot." + role), label, note, gaps].join(" · "), problem ? "bad" : ""));
    }
  }
  $("meters-form").querySelector("button[type=submit]").disabled = !$("grid-import").querySelector("option:not(:disabled):not([value=''])");
  $("reset-meters").disabled = !prefs.meters;
  const b = data.monthly_bill || {};
  const explanation = [t("pilot." + (b.status === "estimated" ? "estimated" : reason))];
  if (b.closed_hours != null) {
    explanation.push(t("pilot.coverage", { hours: b.closed_hours, missing: b.past_gap_hours, out: b.export_gap_hours }));
    explanation.push(t("pilot." + b.export_assumption));
  }
  if (b.projected_month_bill != null) {
    explanation.push(t(b.export_credit == null ? "pilot.import_bill" : "pilot.net", {
      gross: fmt(b.gross_import_cost), credit: fmt(b.export_credit), fixed: fmt(b.fixed_charge),
      total: fmt(b.projected_month_bill), cur: b.currency,
      rounding: b.rounding_adjustment ? t("pilot.rounding", { value: fmtSigned(b.rounding_adjustment) }) : "",
    }));
  }
  $("cost-explanation").textContent = explanation.join(" ");
  const issued = data.issued_accuracy || {};
  $("issued-evidence").textContent = t("pilot.issued", {
    days: issued.count ?? 0, wape: fmt(issued.wape_pct, 2, "%"), bias: fmtSigned(issued.bias_pct, 2, "%"),
  });
}

function feedback(key, ok) {
  const banner = $("pilot-feedback");
  banner.className = "banner " + (ok ? "banner-ok" : "banner-warn");
  banner.textContent = t("pilot." + key);
}

let busy = false;
function setBusy(value) {
  busy = value;
  for (const btn of document.querySelectorAll(".pilot-form button, .topbar button, .lang-option, #pilot-next")) {
    if (value) btn.dataset.wasDisabled = String(btn.disabled);
    btn.disabled = value || btn.dataset.wasDisabled === "true";
  }
}

async function recalculate(edit = null) {
  if (busy) return false;
  setBusy(true);
  $("pilot-feedback").classList.add("hidden");
  let saved = false;
  try {
    if (edit) {
      const result = await fetch("./api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...edit, revision: _latestSettings?.revision }),
      });
      if (!result.ok) throw Error("settings");
      _latestSettings = await result.json();
      saved = true;
      _latestHistory = [];
      _latestSummary = { mode: _latestSummary?.mode, is_demo: _latestSummary?.is_demo, availability: { state: "unavailable" } };
      renderAll();
    }
    const response = await fetch("./api/mvp/refresh", { method: "POST" });
    const data = await response.json();
    if (!response.ok) {
      if (data.snapshot) _latestSummary = data.snapshot;
      if (_latestSettings) _latestSettings.worker_error = data.error;
      throw Error("offline");
    }
    _latestSummary = data;
    if (_latestSettings) _latestSettings.worker_error = null;
    _latestHistory = data.accuracy_history || [];
    if (saved) feedback("saved", true);
  } catch {
    if (edit && !saved) {
      feedback("invalid_settings", false);
      return false;
    }
    const old = _latestSummary || {};
    const age = rows => rows?.map(row => row.state === "fresh" ? { ...row, state: "stale" } : row);
    _latestSummary = {
      ...old,
      insights: null, outlook: null, price_entities: [], tariff_comparison: null,
      media: null, media_candidates: [], learning: null, worker: null,
      sources: age(old.sources),
      home_candidates: age(old.home_candidates),
      home: old.home && { ...old.home, bindings: age(old.home.bindings) },
      energy: old.energy && { ...old.energy, states: Object.fromEntries(
        Object.entries(old.energy.states).map(([k, v]) => [k, v === "fresh" ? "stale" : v])) },
      availability: { ...old.availability, state: "stale" },
      tomorrow_forecast: {}, monthly_bill: {}, autonomy: { ...old.autonomy, readiness_gates: [] },
    };
    feedback(saved ? "saved_offline" : "offline", false);
  } finally {
    setBusy(false);
    if (!edit || saved) renderAll();
  }
  return saved;
}

$("pilot-next").addEventListener("click", () => {
  const next = $("pilot-next").dataset.next;
  if (next === "refresh") recalculate();
  else if (next === "meters") $("grid-import").focus();
  else setActiveView(next);
});
$("meters-form").addEventListener("submit", event => {
  event.preventDefault();
  recalculate({ meters: { import: $("grid-import").value, export: $("grid-export").value || null } });
});
$("reset-meters").addEventListener("click", () => recalculate({ meters: null }));

$("refresh-btn").addEventListener("click", () => recalculate());

// The scheduler already reads HA. Refresh an open overview from that local snapshot
// without running new meter queries or replacing an editor that is in use.
let checkingSnapshot = false;
async function syncOverview() {
  if (busy || checkingSnapshot || document.hidden || _activeView !== "overview" || !_latestSummary) return;
  const current = _latestSummary;
  checkingSnapshot = true;
  try {
    const response = await fetch("./api/mvp/summary", { cache: "no-store" });
    if (!response.ok) return;
    const next = await response.json();
    if (busy || _activeView !== "overview" || _latestSummary !== current ||
        next.settings_revision !== _latestSettings?.revision ||
        (next.run_id === current.run_id && next.availability?.state === current.availability?.state)) return;
    _latestSummary = next;
    _latestHistory = next.accuracy_history || [];
    renderAll();
  } catch {
    // Keep the dated readings and let the resident retry explicitly.
    if (_latestSummary === current && !busy) feedback("offline", false);
  } finally {
    checkingSnapshot = false;
  }
}
document.addEventListener("visibilitychange", syncOverview);
window.setInterval(syncOverview, 300000);
loadInitial();
