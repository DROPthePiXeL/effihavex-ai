// Dashboard of closed Recorder intervals. Only static vector art uses markup.
const $ = id => document.getElementById(id);
function element(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children.filter(c => c != null));
  return node;
}
const block = (cls, ...children) => element("div", cls, ...children);
const span = (cls, ...children) => element("span", cls, ...children);
function button(cls, action, ...children) {
  const node = element("button", cls, ...children);
  node.type = "button";
  node.onclick = action;
  return node;
}
const paths = {
  overview: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  costs: "M3 8h17v12H3zM3 8V5l14-2v5M21 12h-6v4h6z",
  media: "M12 2C10 6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8-7-12ZM9 14q0 3 3 3",
  insights: "M3 4v16h18M7 16v-6m5 6V5m5 11v-3m-10-7h1m8 1 2 2 4-5",
  forecasts: "M3 20V4m0 16h18M6 15l4-5 4 2 7-8m-6 0h6v6",
  home: "M2 11 12 3l10 8M5 9v12h14V9M10 21v-7h4v7",
  sources: "M3 3h7v6H3zM14 15h7v6h-7zM7 9v6q0 3 3 3h4m3-3V9q0-3-3-3h-4",
  autonomy: "M12 2 4 5v7q0 6 8 10 8-4 8-10V5zM9 12l2 2 4-5",
  settings: "M3 6h4m5 0h9M3 18h10m5 0h3M7 4h5v4H7zm6 12h5v4h-5z",
  theme: "M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z",
  refresh: "M20 11A8 8 0 0 0 6 6L3 9m0-6v6h6M4 13a8 8 0 0 0 14 5l3-3m0 6v-6h-6",
  import: "M5 4h14M12 4v16m-6-6 6 6 6-6",
  export: "M5 20h14M12 20V4m-6 6 6-6 6 6",
  pv: "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0",
  battery: "M2 6h17v12H2zM22 10v4M6 10v4m4-4v4m4-4v4",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  plug: "M8 3v5m8-5v5M5 8h14v4a7 7 0 0 1-14 0zM12 19v3",
  bill: "M5 3h14v18l-3-2-4 2-4-2-3 2zM9 8h6M9 12h4",
};
function icon(key) {
  const wrapper = span("desk-icon");
  wrapper.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' + paths[key] + '"/></svg>';
  return wrapper;
}

function readOption(key) {
  try { return localStorage.getItem("ehx." + key); } catch { return null; }
}
const options = {
  theme: readOption("theme") || (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
  mode: readOption("mode") === "expert" ? "expert" : "basic",
};
export function renderShell(lang, name, version) {
  const pl = lang === "pl";
  for (const nav of document.querySelectorAll(".nav-btn")) {
    nav.replaceChildren(icon(nav.dataset.view), span("", nav.textContent));
  }
  $("app-version").textContent = version ? "v" + version : "";
  $("home-title").textContent = name || "";
  const refresh = $("refresh-btn");
  refresh.setAttribute("aria-label", refresh.textContent);
  refresh.replaceChildren(icon("refresh"), span("", refresh.textContent));
  function display() {
    const dark = options.theme === "dark", expert = options.mode === "expert";
    const mode = expert ? (pl ? "Ekspert" : "Expert") : (pl ? "Podstawowy" : "Basic");
    const theme = dark ? (pl ? "Ciemny" : "Dark") : (pl ? "Jasny" : "Light");
    Object.assign(document.documentElement.dataset, options);
    for (const key of ["mode", "theme"]) {
      const isMode = key === "mode";
      const text = isMode ? mode : theme;
      const title = isMode ? (pl ? "Tryb ekspercki" : "Expert mode") : (pl ? "Ciemny motyw" : "Dark theme");
      for (const btn of [$(key + "-switch"), $("settings-" + key)]) {
        btn.replaceChildren(icon(isMode ? "settings" : dark ? "pv" : "theme"), span("", text));
        btn.setAttribute("aria-pressed", isMode ? expert : dark);
        btn.setAttribute("aria-label", title);
        btn.title = title;
        btn.onclick = () => {
          options[key] = isMode ? (expert ? "basic" : "expert") : (dark ? "light" : "dark");
          try { localStorage.setItem("ehx." + key, options[key]); } catch { /* Ingress may limit storage. */ }
          display();
        };
      }
    }
  }
  display();
}

// Each face follows the same pair of projected axes. Panels appear only with a PV source.
function house(solar) {
  const scene = block("house-art");
  scene.innerHTML = '<svg aria-hidden="true" viewBox="0 0 260 226">' +
    '<path fill="var(--ehx-sidebar-background)" opacity=".12" d="M5 162 122 95l134 66-116 65Z"/>' +
    '<path fill="#438481" d="M5 143v11l126 64 124-66v-11z"/>' +
    '<path fill="#6ca49a" d="M5 143v11l126 64v-11z"/>' +
    '<path fill="#b9dcc3" d="m5 143 122-64 128 62-124 66Z"/>' +
    '<path fill="#99c7ae" d="m5 143 122-64 54 28-121 64Z"/>' +
    '<path fill="#69988e" opacity=".6" d="m21 140 74-46 121 46-79 43z"/>' +
    '<path fill="#f3ead4" d="m97 163 16-8 66 27-16 8z"/>' +
    '<path fill="#c1ccdf" d="M62 88v53l77 39V119L97 49Z"/>' +
    '<path fill="#fff3dd" d="M139 119v61l72-38V80Z"/>' +
    '<path fill="#6b80a8" d="m62 134 77 39v7l-77-39z"/>' +
    '<path fill="#cbb89c" d="m139 173 72-38v7l-72 38z"/>' +
    '<path fill="#263860" d="M82 144v-38l21 11v38zm32-3v-22l15 8v22zm-24-49V77l13 7v15z"/>' +
    '<path fill="#ffcb76" d="M86 124v-13l13 7v13zm31 14v-14l9 5v14zM93 90v-8l7 4v8z"/>' +
    '<path fill="#405580" d="m149 129 51-27v31l-51 27z"/>' +
    '<path fill="#ffce80" d="m153 131 43-23v23l-43 23z"/>' +
    '<path stroke="#405580" stroke-width="3" d="M166 123v25m15-33v25"/>' +
    '<path fill="#162745" d="m48 89 46-50 77-37 51 84-80 42-48-78-40 45Z"/>' +
    '<path fill="#344b78" d="m94 39 77-37 51 77-80 42Z"/>' +
    '<path fill="#5975a1" d="m48 89 46-50 48 82v7L94 50 54 95Z"/>' +
    '<path fill="none" stroke="#667e9c" stroke-width="1" d="m103 54 78-37m-68 53 78-38m-68 55 78-39m-68 55 78-40"/>' +
    (solar ? '<g transform="matrix(1 -.5 .63 1 113 48)" stroke="#97cceb"><path fill="#1d3962" d="M0 0h58v46H0z"/><path d="M0 23h58M19 0v46M39 0v46"/></g>' : '') +
    '<path fill="#876e57" d="M36 143v-21h5v21zm184-1v-26h5v26z"/>' +
    '<path fill="#338774" d="m22 122 16-49 17 49-17 10Zm183 1 18-56 18 56-18 10Z"/>' +
    '<path fill="#69ad89" d="m22 122 16-49v59Zm183 1 18-56v66Z"/>' +
    '<path fill="#246d64" d="m26 111 12-38 13 38-13 8Zm183-2 14-42 14 42-14 8Z"/>' +
    '<path fill="#7abd94" d="m26 111 12-38v46Zm183-2 14-42v50Z"/></svg>';
  return scene;
}

let periodKey;
let role = "import";
function sparkline(values) {
  if (values.length < 2 || !values.every(Number.isFinite)) return null;
  const max = Math.max(...values), min = Math.min(...values);
  const pts = values.map((value, i) => (i * 84 / (values.length - 1)) + "," +
    (max === min ? 14 : 27 - (value - min) * 25 / (max - min)));
  const spark = span("spark");
  spark.innerHTML = '<svg viewBox="0 0 84 30" aria-hidden="true"><polyline fill="none" stroke="currentColor" stroke-width="2.3" points="' + pts.join(" ") + '"/></svg>';
  return spark;
}

export function renderDashboard({ data, prefs, lang, go, refresh, reason }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const energy = data.energy || {};
  const sources = energy.sources || {}, states = energy.states || {};
  const forecast = data.tomorrow_forecast || {}, bill = data.monthly_bill || {};
  const periods = energy.periods || {}, grid = data.availability || {};
  const labels = {
    import: t("Pobór z sieci", "Grid import"), export: t("Oddano do sieci", "Grid export"),
    pv: t("Produkcja PV", "Solar production"), home: t("Zużycie domu", "Home use"),
    battery_charge: t("Ładowanie", "Charging"), battery_discharge: t("Rozładowanie", "Discharging"),
  };
  const names = {
    hour: t("Ostatnia godzina", "Last hour"), today: t("Dzisiaj", "Today"),
    yesterday: t("Wczoraj", "Yesterday"), week: t("7 dni", "7 days"), month: t("Ten miesiąc", "This month"),
  };
  const zone = data.time_zone || "UTC";
  const formatter = options => new Intl.DateTimeFormat(lang, { timeZone: zone, ...options });
  const date = formatter({ day: "numeric", month: "short" });
  const clock = formatter({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  const offsetClock = formatter({ hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "shortOffset" });
  const fmt = (val, unit = "kWh", digits = 2) => Number.isFinite(val)
    ? val.toLocaleString(lang, { maximumFractionDigits: digits, minimumFractionDigits: digits }) + (unit ? " " + unit : "") : "—";
  const stamp = iso => iso ? date.format(new Date(iso)) + ", " + clock.format(new Date(iso)) : "—";
  const short = iso => date.format(new Date(iso));
  const pct = value => fmt(value * 100, "%", 0);
  const gaps = t("Brak pełnych danych", "Incomplete data");
  const checkRates = t("Sprawdź stawki", "Check rates");
  const link = (text, target) => button("desk-link", () => go(target), text, icon("arrow"));
  const stateText = {
    fresh: t("Aktualny", "Fresh"), stale: t("Nieaktualny", "Stale"),
    invalid: t("Błędny", "Invalid"), unavailable: t("Niedostępny", "Unavailable"),
  };
  const symbol = key => key.startsWith("battery") ? "battery" : key;
  const left = ["import", "pv", "battery_discharge"].filter(k => k === "import" || sources[k]);
  const right = ["home", "export", "battery_charge"].filter(k => k === "home" || sources[k]);
  const keys = [...left, ...right];
  const unresolved = ["pv", "battery_charge", "battery_discharge"].filter(key =>
    !sources[key] && (data.sources || []).some(item => item.role === key));
  if (!keys.includes(role) || !sources[role]) role = keys.find(k => sources[k]) || "import";
  if (!periodKey) periodKey = periods.today?.hours === 0 ? "yesterday" : "today";
  const root = $("energy-dashboard");
  const tabs = block("period-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", t("Okres pomiarów", "Meter interval"));
  const range = block("period-range");
  const gridBox = block("desk-grid");
  const meters = block("metrics");
  const head = block("period-head", tabs, range);
  const notices = block("desk-notices");
  root.replaceChildren(head, notices, meters, gridBox);
  for (const [key, title] of Object.entries(names)) {
    const tab = button("period", () => { periodKey = key; draw(); }, title);
    tab.dataset.period = key;
    tabs.append(tab);
  }
  const meterInfo = () => {
    const stale = grid.state === "stale";
    const view = grid.state !== "fresh" || data.selection_issues?.export ? "sources" : null;
    if (view) {
      notices.append(block("desk-notice", span("", reason), stale ?
        button("desk-link", refresh, t("Odśwież dane", "Refresh"), icon("refresh")) :
        link(t("Wybierz licznik", "Select meter"), view)));
    } else if (!prefs.home) {
      notices.append(block("desk-notice setup-note",
        span("", t("Nazwij dom, dodaj pokoje i przypisz do nich liczniki.", "Name your home, add rooms and assign meters.")),
        link(t("Skonfiguruj dom", "Set up home"), "home")));
    }
    if (unresolved.length) {
      notices.append(block("desk-notice", span("", t("Brak jednoznacznego pomiaru · ", "No unambiguous reading · ") +
        unresolved.map(key => labels[key]).join(", ")), link(t("Sprawdź przypisania", "Check assignments"), "home")));
    }
  };
  meterInfo();

  function metric(key, label, value, note, target, series = []) {
    const action = () => go(target);
    return button("card metric tone-" + key, action,
      span("metric-head", icon(key), label, icon("arrow")),
      span("metric-number", value, sparkline(series)), span("metric-note", note));
  }

  function draw() {
    const p = periods[periodKey] || {};
    const rows = p.series || [], totals = p.totals || {}, coverage = p.coverage || {};
    const daily = periodKey === "week" || periodKey === "month";
    const timeLabel = row => daily ? short(row.start) :
      offsetClock.format(new Date(row.start)) + " – " + clock.format(new Date(row.end));
    const empty = p.hours === 0 ? t("Brak zamkniętych godzin", "No closed hours") : gaps;
    const costHint = !energy.cost_scope ? checkRates : p.cost == null ? empty :
      energy.cost_scope === "net" ? t("Po odliczeniu eksportu", "After export credit") : t("Tylko pobór", "Import only");
    for (const tab of tabs.children) tab.setAttribute("aria-pressed", tab.dataset.period === periodKey);
    range.replaceChildren(span("", p.start ? stamp(p.start) + " – " + stamp(p.end) : zone),
      span("expert-only", zone + " · " + (p.hours ?? 0) + " h"));
    meters.replaceChildren(
      metric("import", labels.import, fmt(totals.import), sources.import ?
        t("Pokrycie ", "Coverage ") + pct(coverage.import) : t("Wybierz licznik", "Select meter"),
        "sources", rows.map(r => r.import)),
      metric("costs", t("Koszt zmienny", "Variable cost"), fmt(p.cost, energy.currency), costHint, "costs", rows.map(r => r.cost)),
      metric("forecasts", t("Pobór jutro", "Import tomorrow"), fmt(forecast.total_p50_kwh),
        forecast.total_p50_kwh == null ? t("Sprawdź historię", "Check history") : t("Prognoza · ", "Forecast · ") + forecast.target_date,
        "forecasts", (forecast.hourly || []).map(r => r.p50_kwh)),
      metric("bill", t("Rachunek", "Monthly bill"), fmt(bill.projected_month_bill, bill.currency),
        bill.projected_month_bill == null ? (bill.confirmed ? gaps : checkRates) : t("Szacunek · ", "Estimate · ") + bill.month, "costs")
    );
    const flow = block("card flow-panel");
    const detail = block("card flow-detail");
    const chart = block("card history-card");
    const devices = block("card devices-card");
    const nodes = [];
    function branch(keys, side) {
      const col = block("flow-side " + side);
      for (const key of keys) {
        const node = button("flow-node tone-" + key, () => {
          if (!sources[key]) go(key === "home" ? "home" : "sources");
          else { role = key; select(); }
        }, span("node-head", icon(symbol(key)), labels[key]),
        element("strong", "", sources[key] ? fmt(totals[key]) : t("+ Przypisz", "+ Assign")));
        node.dataset.flow = key;
        node.classList.toggle("no-reading", totals[key] == null);
        nodes.push(node);
        col.append(node);
      }
      return col;
    }
    const scene = block("flow-scene", branch(left, "inbound"), house(Boolean(sources.pv)), branch(right, "outbound"));
    flow.append(block("desk-row", element("h3", "", t("Przepływ energii", "Energy flow")),
      span("desk-tag", t("Zamknięte godziny", "Closed hours"))), scene,
      block("desk-row flow-caption", span("", t("Wybierz przepływ, aby zobaczyć pomiary.", "Select a flow to inspect readings.")),
        link(t("Mój dom", "My home"), "home")));
    function select() {
      for (const node of nodes) node.setAttribute("aria-pressed", node.dataset.flow === role && Boolean(sources[role]));
      const eid = sources[role], measured = totals[role] != null;
      const source = (data.sources || []).find(item => item.entity_id === eid);
      const binding = data.home?.bindings?.find(item => item.entity_id === eid);
      const line = (title, value) => block("desk-row detail-line", span("", title), element("strong", "", value));
      const peak = rows.reduce((best, row) => Number.isFinite(row[role]) &&
        (!best || row[role] > best[role]) ? row : best, null);
      const target = ["import", "export"].includes(role) ? "sources" : "home";
      const track = element("meter", "coverage");
      track.min = 0;
      track.max = 1;
      track.value = coverage[role] || 0;
      track.setAttribute("aria-label", t("Pokrycie", "Coverage"));
      const time = source?.latest_measurement;
      const observedAt = grid.last_success || data.generated_at;
      detail.replaceChildren(
        block("desk-row", element("h3", "", labels[role]),
          span("desk-tag", stateText[states[role]] || stateText.unavailable)),
        block("detail-total", fmt(totals[role])),
        span("detail-source", binding?.name || eid || t("Brak przypisania", "Unassigned")),
        line(t("Pokrycie", "Coverage"), pct(coverage[role])), track,
        line(t("Ostatni odczyt", "Last reading"), stamp(time)),
        line(t("Odświeżono", "Refreshed"), stamp(observedAt)),
        block("detail-note", measured ? t("Pomiar · ", "Measured · ") + names[periodKey] : empty),
        block("expert-only detail-source", (binding?.name ? eid + " · " : "") + zone),
        link(target === "home" ? t("Edytuj powiązania", "Edit bindings") : t("Sprawdź źródła", "Inspect sources"), target)
      );
      drawChart(peak);
    }

    function drawChart(peak) {
      const title = daily ? t("Profil dzienny", "Daily profile") : t("Profil godzinowy", "Hourly profile");
      chart.replaceChildren(block("desk-row", element("h3", "", title), span("desk-tag", labels[role] + " · kWh")));
      if (!peak) {
        chart.append(block("desk-empty", span("", empty), link(t("Sprawdź pomiary", "Check meters"), "sources")));
        return;
      }
      const bars = block("profile-bars tone-" + role);
      const ceiling = Math.max(peak[role], 0.001);
      const tip = block("profile-tip");
      const axis = block("profile-axis");
      const peakTime = timeLabel(peak);
      rows.forEach((row, i) => {
        const value = row[role];
        const text = timeLabel(row) + " · " + (value == null ? t("Brak pomiaru", "Missing reading") : fmt(value, "kWh", 3));
        const cost = role === "import" && row.cost != null ?
          t("Koszt zmienny ", "Variable cost ") + fmt(row.cost, energy.currency) : "";
        const price = role === "import" && row.import_rate != null ? fmt(row.import_rate, energy.currency + "/kWh", 4) : "";
        const info = [text, price, cost].filter(Boolean).join(" · ");
        const bar = span("bar-fill");
        bar.style.height = (value == null ? 100 : 100 * value / ceiling) + "%";
        function inspect() {
          for (const item of bars.children) item.classList.toggle("highlight", item === btn);
          tip.textContent = info;
        }
        const btn = button("bar-slot" + (value == null ? " gap" : ""), inspect, bar);
        btn.onfocus = btn.onpointerenter = inspect;
        btn.setAttribute("aria-label", info);
        bars.append(btn);
        if (row === peak) inspect();
        const tick = daily ? new Date(row.start).toLocaleDateString(lang, { timeZone: zone, day: "numeric", month: "numeric" }) : clock.format(new Date(row.start));
        axis.append(span("", i % Math.ceil(rows.length / 6) === 0 ? tick : ""));
      });
      const hasGaps = rows.some(row => row[role] == null);
      chart.append(block("desk-row peak-note", span("", t("Najwięcej", "Highest") + " · " + peakTime + " · " + fmt(peak[role])),
        hasGaps ? span("gap-key", t("Luki", "Gaps")) : null), bars, axis, tip);
    }

    const bound = (data.home?.bindings || []).filter(b => b.role === "device");
    const readings = new Map((p.devices || []).map(device => [device.entity_id, device.kwh]));
    const assigned = new Set(bound.map(b => b.entity_id));
    for (const device of p.devices || []) {
      if (!assigned.has(device.entity_id)) bound.push({ ...device, automatic: true });
    }
    const ranked = bound.map(b => ({ ...b, kwh: readings.get(b.entity_id) ?? null }))
      .sort((a, b) => (b.kwh ?? -1) - (a.kwh ?? -1));
    devices.append(block("desk-row", element("h3", "", t("Urządzenia", "Devices")), span("desk-tag", String(ranked.length))));
    if (!ranked.length) {
      devices.append(block("desk-empty", icon("plug"), span("", t("Przypisz podliczniki do urządzeń i pokoi.", "Assign submeters to devices and rooms."))));
    } else {
      const list = block("device-list");
      for (const item of ranked) {
        const bar = block("device-bar");
        bar.style.width = (ranked[0].kwh ? (item.kwh || 0) / ranked[0].kwh * 100 : 0) + "%";
        list.append(block("device-item", block("desk-row", element("strong", "", item.name), span("", fmt(item.kwh))),
          span("detail-source", item.automatic ? t("Energia HA", "HA Energy") : item.room || item.entity_id), bar));
      }
      devices.append(list, span("detail-note", t("Podliczniki mogą się pokrywać. Nie sumujemy ich.", "Submeter readings can overlap and are shown separately.")));
    }
    devices.append(link(t("Zarządzaj urządzeniami", "Manage devices"), "home"));
    gridBox.replaceChildren(flow, detail, chart, devices);
    select();
  }
  draw();
}
