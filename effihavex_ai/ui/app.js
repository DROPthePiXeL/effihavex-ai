// Zero-build native ESM Ingress UI for EffiHavex AI HAOS Add-on MVP (L0 read-only).
// Uses relative ./api/... URLs for full compatibility with Home Assistant Ingress.

const $ = (id) => document.getElementById(id);

function fmt(val, digits = 2, suffix = "") {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  return `${Number(val).toFixed(digits)}${suffix}`;
}

function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== "") node.textContent = text;
  return node;
}

function formatLocalTime(iso, tz) {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("pl-PL", {
      timeZone: tz || "Europe/Warsaw",
      dateStyle: "short",
      timeStyle: "medium",
    }).format(new Date(iso));
  } catch {
    return String(iso);
  }
}

function niceAxisStep(maxVal) {
  const candidates = [0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0, 20.0];
  for (const step of candidates) {
    const ticks = Math.ceil(maxVal / step);
    if (ticks <= 6 && ticks >= 2) return { step, top: ticks * step };
  }
  const fallbackStep = Math.ceil(maxVal / 5);
  return { step: fallbackStep, top: fallbackStep * 5 };
}

function pluralDuplicates(n) {
  if (n === 1) return "1 duplikat";
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) return `${n} duplikaty`;
  return `${n} duplikatów`;
}

function translateRole(role) {
  const map = {
    import: "pobór",
    export: "eksport",
    pv: "fotowoltaika (PV)",
    battery_charge: "ładowanie baterii",
    battery_discharge: "rozładowanie baterii",
  };
  return map[role] || role || "—";
}

function translateStatus(status) {
  const map = {
    healthy: "OK",
    degraded: "Ostrzeżenie",
    fault: "Błąd",
  };
  return map[status] || status || "—";
}

function translateSourceType(srcType) {
  const map = {
    statistics: "statystyki długoterminowe",
    history: "historia surowa",
    none: "brak danych",
  };
  return map[srcType] || "odczyt lokalny";
}

function fmtSigned(val, digits = 2, suffix = "") {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}${suffix}`;
}

function renderForecastChart(hourly) {
  const wrap = $("forecast-chart");
  wrap.replaceChildren();
  if (!Array.isArray(hourly) || hourly.length === 0) {
    wrap.append(el("p", "Brak danych godzinowych do wyświetlenia.", "muted"));
    return;
  }
  const w = 960;
  const h = 240;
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

  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Wykres prognozy godzinowej na jutro (kWh)");

  const mk = (tag, attrs) => {
    const n = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    return n;
  };

  const unitLbl = mk("text", {
    x: padL, y: padT - 9, "text-anchor": "start",
    fill: "var(--ehx-text-secondary)", "font-size": 11, "font-weight": 600,
  });
  unitLbl.textContent = "kWh";
  svg.append(unitLbl);

  const tickCount = Math.round(top / step);
  for (let s = 0; s <= tickCount; s++) {
    const yVal = step * s;
    const y = yAt(yVal);
    svg.append(mk("line", { x1: padL, y1: y, x2: w - padR, y2: y, stroke: "var(--ehx-border)", "stroke-width": 1 }));
    const lbl = mk("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: "var(--ehx-text-secondary)", "font-size": 11 });
    lbl.textContent = step < 1 ? yVal.toFixed(2).replace(/0$/, "") : yVal.toFixed(1);
    svg.append(lbl);
  }

  const upperPts = hourly.map((pt, i) => `${xAt(i).toFixed(1)},${yAt(pt.p90_kwh ?? pt.p50_kwh).toFixed(1)}`);
  const lowerPts = [...hourly].reverse().map((pt, ri) => {
    const i = hourly.length - 1 - ri;
    return `${xAt(i).toFixed(1)},${yAt(pt.p10_kwh ?? pt.p50_kwh).toFixed(1)}`;
  });
  svg.append(mk("polygon", {
    points: [...upperPts, ...lowerPts].join(" "),
    fill: "var(--ehx-data-forecast)",
    "fill-opacity": "0.18",
  }));

  const p50Path = hourly
    .map((pt, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(pt.p50_kwh).toFixed(1)}`)
    .join(" ");
  svg.append(mk("path", {
    d: p50Path,
    fill: "none",
    stroke: "var(--ehx-data-forecast)",
    "stroke-width": 2.5,
  }));

  hourly.forEach((pt, i) => {
    if (i % 3 === 0 || i === hourly.length - 1) {
      const lbl = mk("text", {
        x: xAt(i), y: h - 10, "text-anchor": "middle",
        fill: "var(--ehx-text-secondary)", "font-size": 11,
      });
      lbl.textContent = pt.local_hour || "";
      svg.append(lbl);
    }
    const dot = mk("circle", {
      cx: xAt(i), cy: yAt(pt.p50_kwh), r: 3, fill: "var(--ehx-data-forecast)",
    });
    const title = mk("title", {});
    title.textContent = `${pt.local_hour}: ${fmt(pt.p50_kwh, 3, " kWh")} (P10–P90: ${fmt(pt.p10_kwh, 2)}–${fmt(pt.p90_kwh, 2)})`;
    dot.append(title);
    svg.append(dot);
  });

  wrap.append(svg);
}

function renderSummary(data) {
  const safety = data.safety || {};
  $("safety-badge").textContent = safety.label || "L0 — tylko odczyt (brak sterowania)";
  const isDemo = Boolean(data.is_demo);
  const modeBadge = $("mode-badge");
  modeBadge.textContent = isDemo ? "Tryb DEMO (MOCK)" : "HAOS Supervisor (LIVE)";
  modeBadge.className = `badge ${isDemo ? "badge-demo" : "badge-info"}`;
  $("demo-banner").classList.toggle("hidden", !isDemo);
  $("error-banner").classList.add("hidden");

  const fc = data.tomorrow_forecast || {};
  $("tomorrow-date").textContent = fc.target_date || "—";
  $("tomorrow-p50").textContent = fmt(fc.total_p50_kwh, 2, " kWh");
  $("tomorrow-band").textContent = `Zakres P10–P90: ${fmt(fc.total_p10_kwh, 2)} – ${fmt(fc.total_p90_kwh, 2)} kWh`;
  renderForecastChart(fc.hourly || []);

  const bill = data.monthly_bill || {};
  const cur = bill.currency || "PLN";
  $("bill-month").textContent = bill.month || "—";
  $("bill-total").textContent = fmt(bill.projected_month_bill, 2, ` ${cur}`);
  $("bill-breakdown").textContent =
    `Zmierzone MTD: ${fmt(bill.month_to_date_kwh, 1, " kWh")} (${fmt(bill.month_to_date_cost, 2, ` ${cur}`)}) · Prognoza: ${fmt(bill.remaining_predicted_kwh, 1, " kWh")}`;
  $("bill-justification").textContent =
    `Stawka: ${fmt(bill.import_rate, 2, ` ${cur}/kWh`)} · Koszt zmienny: ${fmt(bill.variable_cost, 2, ` ${cur}`)} · Opłata stała: ${fmt(bill.fixed_charge, 2, ` ${cur}/mies.`)}`;

  const y = data.yesterday_observer_check;
  $("yesterday-kwh").textContent = y ? fmt(y.value_kwh, 2, " kWh") : "—";
  $("yesterday-meta").textContent = y
    ? `${y.date || "—"} · Pokrycie: ${y.coverage != null ? Math.round(y.coverage * 100) + "%" : "—"} (${translateSourceType(y.source_type)})`
    : "Brak źródła poboru";

  const ev = data.accuracy_evaluation || {};
  const hMap = ev.horizons || {};
  const hHourly = hMap.hourly || {};
  const hDaily = hMap.daily || {};
  $("wape-local").textContent = fmt(hHourly.local_model?.wape_pct, 2, "%");
  const dpp = hHourly.wape_delta_pp;
  const deltaEl = $("wape-delta");
  if (dpp !== null && dpp !== undefined) {
    deltaEl.textContent = `vs baza (${fmt(hHourly.week_ago_baseline?.wape_pct, 2, "%")}): ${fmtSigned(dpp, 2, " p.p.")}`;
    deltaEl.className = `kpi-sub ${dpp <= 0 ? "good" : "warn"}`;
  } else {
    deltaEl.textContent = "vs baza tydzień wcześniej: —";
    deltaEl.className = "kpi-sub";
  }
  const dailyWape = hDaily.local_model?.wape_pct;
  const dailyBias = hDaily.local_model?.bias_pct;
  $("wape-daily-summary").textContent =
    `WAPE 24 h: ${fmt(dailyWape, 2, "%")} · Bias: ${fmtSigned(dailyBias, 2, "%")}`;

  const biasWarn = $("bill-bias-warning");
  if (dailyBias !== null && dailyBias !== undefined && Math.abs(Number(dailyBias)) >= 5.0) {
    biasWarn.classList.remove("hidden");
    biasWarn.textContent =
      `Uwaga na dryft modelu (${fmtSigned(dailyBias, 2, "%")}): systematyczne odchylenie dobowe kumuluje się w skali miesiąca i może zniekształcać prognozowany rachunek.`;
  } else {
    biasWarn.classList.add("hidden");
  }

  const fallbackNote = ev.i168_fallback_used_hours > 0
    ? ` · Użyto danych zastępczych dla brakujących lagów 7-dniowych (${ev.i168_fallback_used_hours} h — obniżona pewność).`
    : "";
  $("eval-meta").textContent = ev.status === "ready"
    ? `${ev.method_label_pl || "Mediana ważona z korektą dryftu vs ten sam dzień tydzień wcześniej"} · ${ev.evaluated_hours} h (${ev.evaluated_days} dni), bez przecieku przyszłości.${fallbackNote}`
    : (ev.reason || "Niewystarczająca historia do samooceny.");

  const accBody = $("accuracy-body");
  accBody.replaceChildren();
  const labels = {
    hourly: "Godzinowy (1 h)",
    block_4h: "Blokowy (4 h)",
    daily: "Dobowy (24 h)",
  };
  const keys = Object.keys(hMap);
  if (keys.length === 0) {
    const tr = el("tr");
    const td = el("td", "Brak wystarczającej historii do wyliczenia metryk WAPE.", "muted");
    td.colSpan = 9;
    tr.append(td);
    accBody.append(tr);
  } else {
    for (const k of keys) {
      const b = hMap[k];
      const lm = b.local_model || {};
      const bm = b.week_ago_baseline || {};
      const tr = el("tr");
      tr.append(
        el("td", labels[k] || k),
        el("td", String(lm.count ?? 0), "num"),
        el("td", fmt(lm.wape_pct, 2, "%"), "num"),
        el("td", fmt(bm.wape_pct, 2, "%"), "num"),
        el("td", b.wape_delta_pp != null ? fmtSigned(b.wape_delta_pp, 2) : "—",
          `num ${b.wape_delta_pp <= 0 ? "good" : "warn"}`),
        el("td", fmt(lm.mae_kwh, 4), "num"),
        el("td", fmt(lm.rmse_kwh, 4), "num"),
        el("td", fmtSigned(lm.mbe_kwh ?? lm.bias_kwh, 4), "num"),
        el("td", fmtSigned(lm.bias_pct, 2, "%"),
          `num ${lm.bias_pct != null && Math.abs(lm.bias_pct) >= 5.0 ? "warn" : ""}`),
      );
      accBody.append(tr);
    }
  }

  const dups = data.duplicate_pairs || [];
  const dupBox = $("duplicates-box");
  if (dups.length > 0) {
    dupBox.classList.remove("hidden");
    dupBox.textContent = `Wykryto i wykluczono z sumowania ${pluralDuplicates(dups.length)}: ` +
      dups.map((d) => `${d.duplicate_entity} ≈ ${d.primary_entity} (różnica ${fmt(d.profile_diff_pct, 2, "%")})`).join("; ");
  } else {
    dupBox.classList.add("hidden");
  }

  const srcBody = $("sources-body");
  srcBody.replaceChildren();
  const sources = data.sources || [];
  if (sources.length === 0) {
    const tr = el("tr");
    const td = el("td", "Nie wykryto źródeł. Skonfiguruj Panel Energia lub dodaj etykiety HA (EffiHavex import / eksport / PV).", "muted");
    td.colSpan = 10;
    tr.append(td);
    srcBody.append(tr);
  } else {
    for (const s of sources) {
      const q = s.quality || {};
      const stCls = q.status === "healthy" ? "good" : (q.status === "degraded" ? "warn" : "bad");
      const provLbl = s.provenance === "ha_energy_panel" ? "Panel Energia" : "Etykieta HA";
      const dupNote = s.excluded_duplicate ? `Wykluczony duplikat (${s.duplicate_of}, Δ ${fmt(s.profile_diff_pct, 2, "%")}). ` : "";
      const tr = el("tr");
      tr.append(
        el("td", s.entity_id || "—", "entity-cell"),
        el("td", translateRole(s.role)),
        el("td", provLbl),
        el("td", s.excluded_duplicate ? "duplikat" : translateStatus(q.status), s.excluded_duplicate ? "warn" : stCls),
        el("td", fmt(q.raw_completeness_pct, 1, "%"), "num"),
        el("td", fmt(q.effective_completeness_pct, 1, "%"), "num"),
        el("td", `${q.natural_night_sleep_hours ?? 0} h`, "num"),
        el("td", `${q.real_gap_hours ?? 0} h`, `num ${(q.real_gap_hours ?? 0) > 0 ? "warn" : ""}`),
        el("td", String(q.counter_drop_count ?? 0), `num ${(q.counter_drop_count ?? 0) > 0 ? "bad" : ""}`),
        el("td", dupNote + (q.note || "")),
      );
      srcBody.append(tr);
    }
  }

  const rb = data.resource_budget || {};
  const tz = data.time_zone || "Europe/Warsaw";
  const autoLvl = String(safety.effective_autonomy || "L0").toUpperCase();
  $("footer-meta").textContent =
    `EffiHavex AI ${data.addon_version || ""} · Wygenerowano: ${formatLocalTime(data.generated_at, tz)} (${tz}) · ` +
    `Wątki: ${rb.compute_threads ?? 1} · Budżet RAM: < ${rb.ram_target_normal_mb ?? 256} MB · ` +
    `Autonomia: ${autoLvl} (wysłane: ${safety.physical_dispatches ?? 0})`;
}

async function loadSummary() {
  try {
    const res = await fetch("./api/mvp/summary", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderSummary(data);
  } catch (err) {
    const box = $("error-banner");
    box.classList.remove("hidden");
    box.textContent = `Błąd odczytu danych MVP: ${err.message || err}`;
  }
}

$("refresh-btn").addEventListener("click", async () => {
  const btn = $("refresh-btn");
  btn.disabled = true;
  try {
    const res = await fetch("./api/mvp/refresh", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    renderSummary(data);
  } catch (err) {
    const box = $("error-banner");
    box.classList.remove("hidden");
    box.textContent = `Odświeżanie nie powiodło się: ${err.message || err}`;
  } finally {
    btn.disabled = false;
  }
});

loadSummary();
