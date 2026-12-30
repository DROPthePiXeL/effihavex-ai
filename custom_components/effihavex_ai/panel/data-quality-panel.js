// Data Quality & Sensor Intelligence panel (Alpha.9, Package D7).
import { renderHeatmapSvg, renderScatterSvg } from "./charts.js";

export async function mount({ root, call, signal, lang, navigate }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let mr = null;
  let dash = null;
  try {
    [mr, dash] = await Promise.all([
      call("building/multi_resource", { payload: {} }),
      call("building/dashboard"),
    ]);
  } catch {
    return;
  }
  if (signal?.aborted) return;

  root.replaceChildren();
  const card = add(root, "section", "", "card compact");
  const head = add(card, "div", "", "section-head");
  add(head, "h3", t("Analiza jakości danych i dostępności czujników", "Sensor Availability & Data Quality Intelligence"));
  add(head, "span", t("Czujniki wirtualne ≠ pomiary fizyczne", "Virtual sensors ≠ physical measurements"), "ehx-badge");

  const hm = mr?.availability_heatmap;
  if (Array.isArray(hm?.rows) && hm.rows.length) {
    card.append(renderHeatmapSvg({ rows: hm.rows, lang }));
  } else {
    add(card, "p", t("Brak wystarczającej historii Recorder dla mapy dostępności.", "Insufficient Recorder history for availability heatmap."), "muted");
  }

  const conflicts = Array.isArray(dash?.mapping_conflicts) ? dash.mapping_conflicts : [];
  const kGrid = add(card, "div", "", "ehx-grid-cards");
  const kpi = (lbl, val) => { const b = add(kGrid, "div", "", "ehx-kpi-card"); add(b, "span", lbl, "muted"); add(b, "strong", val); };
  kpi(t("Konflikty mapowania", "Mapping conflicts"), String(conflicts.length));
  kpi(t("Jakość powietrza (IAQ proxy)", "IAQ proxy (virtual)"), mr?.iaq?.status || t("Brak czujników", "Unavailable"));
  kpi(t("Wykryte urządzenia", "Discovered devices"), String(dash?.device_count ?? 0));

  if (mr?.iaq?.note) {
    add(card, "p", `${t("Pochodzenie IAQ", "IAQ provenance")}: ${mr.iaq.note}`, "muted");
  }

  if (Array.isArray(mr?.cross_sensor_points) && mr.cross_sensor_points.length) {
    card.append(renderScatterSvg({ points: mr.cross_sensor_points, xLabel: "Sensor A", yLabel: "Sensor B", lang }));
  } else {
    add(card, "p", t("Brak par czujników do wykresu rozrzutu dryfu.", "No paired sensors available for cross-sensor drift scatter."), "muted");
  }

  if (typeof navigate === "function") {
    const row = add(card, "div", "", "ehx-chip-row");
    const fixBtn = add(row, "button", t("Napraw brakujące czujniki w Kreatorze", "Fix missing sensors in Wizard"));
    fixBtn.type = "button";
    fixBtn.onclick = () => navigate("setup-wizard");
  }
}
