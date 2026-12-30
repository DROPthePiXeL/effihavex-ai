// History, Savings Attribution & Sanitized Export Center (SCR-E03, P09 / P10)
import { renderSankeySvg } from "./charts.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let report = null;
  try {
    report = await call("building/export_report");
  } catch {
    root.textContent = t("Centrum eksportu jest chwilowo niedostępne.", "Export center is temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;

  root.replaceChildren();
  const top = add(root, "section", "", "card compact");
  add(top, "h2", t("Historia, raporty i bezpieczny eksport", "History, Attribution & Sanitized Export Center"));
  add(top, "p", t(
    "Przed udostępnieniem sprawdź podgląd raportu technicznego. Wynik dobowy znajduje się w osobnym raporcie L0.",
    "Review the technical report before sharing. The daily result is in the separate L0 report.",
  ), "muted");

  const grid = add(top, "div", "", "ehx-grid-cards");
  const kpi = (k, v) => { const c = add(grid, "div", "", "ehx-kpi-card"); add(c, "span", k, "muted"); add(c, "strong", v); };
  kpi(t("Integralność SQLite", "SQLite integrity"), report.database?.integrity_ok === true ? "OK" : String(report.database?.detail || "—"));
  kpi(t("Wersja schematu DB", "DB schema version"), `v${report.database?.schema_version ?? "?"}`);
  kpi(t("Watchdog SW / HW", "Watchdog SW / HW"), `${report.governor?.watchdog?.software_watchdog_ok ? "OK" : "ERR"} / ${report.governor?.watchdog?.hardware_watchdog_verified ? "OK" : "NO"}`);
  kpi(t("Oczekujące zadania", "Queued jobs"), String(report.governor?.pending_total ?? "—"));

  const flow = add(root, "section", "", "card compact");
  add(flow, "h3", t("Bilans zasobów (Sankey)", "Resource Balance (Sankey)"));
  const bal = report.resource_balance;
  if (bal?.reconciled === true && bal.boundary && bal.unit && Date.parse(bal.start) < Date.parse(bal.end)
      && Array.isArray(bal.sources) && bal.sources.length && Array.isArray(bal.targets) && bal.targets.length) {
    flow.append(renderSankeySvg({
      sources: bal.sources,
      targets: bal.targets,
      unit: bal.unit,
      lang,
    }));
  } else {
    add(flow, "p", t(
      "Brak uzgodnionego bilansu za wspólny okres. Sam odczyt z sieci nie określa zużycia domu.",
      "No reconciled balance for a shared interval. A grid reading alone cannot determine whole-home consumption.",
    ), "muted");
  }

  const dlRow = add(top, "div", "", "ehx-chip-row");
  const dlBtn = add(dlRow, "button", t("Pobierz JSON", "Download JSON"), "primary");
  dlBtn.type = "button";
  dlBtn.onclick = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "effihavex-redacted-report.json";
    document.body.append(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const pre = add(top, "details", "", "ehx-explain-box");
  add(pre, "summary", t("Podgląd zredagowanego pakietu JSON", "Preview redacted JSON bundle"));
  add(pre, "pre", JSON.stringify(report, null, 2));
}
