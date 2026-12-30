// Read-only Meter Intelligence, Data Quality Score, 3-phase V/A/P/E diagnostics, and mapping view.
import { renderThreePhaseSvg } from "./charts.js";

export async function mount({ root, call, signal, lang, refresh }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    parent.append(el);
    return el;
  };
  const data = await call("intelligence/meter_intelligence");
  if (signal?.aborted) return;
  root.replaceChildren();

  const card = add(root, "section", "", "card compact");
  add(card, "h2", t("Analiza liczników i jakość danych", "Meter intelligence & data quality"));
  add(
    card,
    "p",
    t(
      "Diagnostyka świeżości, kompletności, bilansu trójfazowego (moc, napięcie, prąd, energia) i resetów liczników.",
      "Diagnostics for freshness, completeness, three-phase balance (power, voltage, current, energy), and counter resets.",
    ),
    "muted",
  );

  const statusText = data?.status === "ready"
    ? t("Gotowy", "Ready")
    : data?.status === "partial"
      ? t("Częściowy", "Partial")
      : t("Niedostępny", "Unavailable");
  const topoText = data?.grid_source_type === "split"
    ? t("Rozdzielony (pobór / oddawanie)", "Split (import / export)")
    : data?.grid_source_type === "signed"
      ? t("Dwukierunkowy (ze znakiem)", "Signed bidirectional")
      : "—";
  const summary = add(card, "dl", "", "diff");
  for (const [label, value] of [
    [t("Status pomiarów", "Measurement status"), statusText],
    [t("Ocena jakości danych", "Data Quality Score"), `${Number(data?.data_quality_score ?? 0)} / 100`],
    [t("Topologia przyłącza", "Grid metering topology"), topoText],
    [t("Wykryte resety licznika", "Counter resets detected"), String(data?.counter_resets_detected ?? 0)],
  ]) {
    const row = add(summary, "div");
    add(row, "dt", label);
    add(row, "dd", value);
  }

  const reasons = Array.isArray(data?.data_quality_reasons) ? data.data_quality_reasons : [];
  if (reasons.length) {
    add(card, "h3", t("Uwagi jakościowe", "Quality notes"));
    const list = add(card, "ul", "", "issue-list");
    for (const reason of reasons) add(list, "li", String(reason));
  }

  const tp = data?.three_phase;
  const detail = data?.three_phase_telemetry;
  const phaseCard = add(root, "section", "", "card compact");
  add(phaseCard, "h3", t("Bilans trójfazowy (L1 / L2 / L3)", "Three-phase balance (L1 / L2 / L3)"));
  if (!tp && !detail) {
    add(
      phaseCard,
      "p",
      t(
        "Brak przypisanych pomiarów per faza. Diagnostyka fazowa aktywuje się po zmapowaniu encji L1/L2/L3.",
        "No per-phase measurements are mapped yet. Three-phase diagnostics activate once L1/L2/L3 sensors are configured.",
      ),
      "muted",
    );
  } else {
    const dl = add(phaseCard, "dl", "", "diff");
    const rows = [];
    if (tp) {
      rows.push(
        ["L1 (P)", `${tp.l1_kw} kW`],
        ["L2 (P)", `${tp.l2_kw} kW`],
        ["L3 (P)", `${tp.l3_kw} kW`],
        [t("Suma faz", "Phase sum"), `${tp.sum_kw} kW`],
        [t("Asymetria", "Imbalance"), `${tp.imbalance_percent}%`],
        [t("Mieszany kierunek faz", "Mixed phase direction"), tp.has_mixed_direction ? t("Tak", "Yes") : t("Nie", "No")],
      );
      if (tp.aggregate_discrepancy_kw != null) {
        rows.push([t("Rozbieżność sumy", "Aggregate discrepancy"), `${tp.aggregate_discrepancy_kw} kW`]);
      }
    }
    if (detail) {
      for (const [k, label, unit] of [
        ["l1_v", "L1 (V)", "V"], ["l2_v", "L2 (V)", "V"], ["l3_v", "L3 (V)", "V"],
        ["l1_a", "L1 (I)", "A"], ["l2_a", "L2 (I)", "A"], ["l3_a", "L3 (I)", "A"],
        ["imported_kwh", t("Energia pobrana", "Imported energy"), "kWh"],
        ["exported_kwh", t("Energia oddana", "Exported energy"), "kWh"],
      ]) {
        if (detail[k] != null) rows.push([label, `${detail[k]} ${unit}`]);
      }
    }
    for (const [label, val] of rows) {
      const row = add(dl, "div");
      add(row, "dt", label);
      add(row, "dd", val);
    }
    const warnings = Array.isArray(detail?.apparent_power_warnings) ? detail.apparent_power_warnings : [];
    if (warnings.length) {
      const ul = add(phaseCard, "ul", "", "issue-list");
      for (const w of warnings) add(ul, "li", String(w));
    }
    if (detail?.billing_aggregation_note) {
      add(phaseCard, "p", String(detail.billing_aggregation_note), "muted");
    }
    const isThree = detail?.l1_kw != null && detail?.l2_kw != null && detail?.l3_kw != null;
    if (isThree || detail?.total_active_kw != null) {
      phaseCard.append(renderThreePhaseSvg({
        isThreePhase: isThree,
        phases: isThree
          ? [
            { phase: "L1", power_w: Number(detail.l1_kw) * 1000, voltage_v: detail.l1_v, current_a: detail.l1_a },
            { phase: "L2", power_w: Number(detail.l2_kw) * 1000, voltage_v: detail.l2_v, current_a: detail.l2_a },
            { phase: "L3", power_w: Number(detail.l3_kw) * 1000, voltage_v: detail.l3_v, current_a: detail.l3_a },
          ]
          : [{ phase: "L1", power_w: Number(detail.total_active_kw) * 1000, voltage_v: detail.l1_v, current_a: detail.l1_a }],
        lang,
      }));
    }
  }

  const mapCard = add(root, "section", "", "card compact");
  add(mapCard, "h3", t("Opcjonalne mapowanie licznika 3-fazowego", "Optional 3-phase meter mapping"));
  const form = add(mapCard, "form", "", "feature-grid");
  const current = data?.telemetry_map || {};
  const inputs = {};
  for (const [key, label] of [
    ["l1_kw", "L1 Power (W/kW)"], ["l2_kw", "L2 Power (W/kW)"], ["l3_kw", "L3 Power (W/kW)"],
    ["l1_v", "L1 Voltage (V)"], ["l2_v", "L2 Voltage (V)"], ["l3_v", "L3 Voltage (V)"],
    ["total_active_kw", t("Moc czynna razem", "Total active power")],
    ["imported_kwh", t("Licznik poboru (kWh)", "Import energy (kWh)")],
    ["exported_kwh", t("Licznik oddawania (kWh)", "Export energy (kWh)")],
  ]) {
    const lbl = add(form, "label", label);
    const inp = document.createElement("input");
    inp.type = "text";
    inp.placeholder = "sensor.dtsu666_...";
    inp.value = current[key] || "";
    lbl.append(inp);
    inputs[key] = inp;
  }
  const save = add(form, "button", t("Zapisz mapowanie licznika", "Save meter mapping"), "primary");
  save.type = "submit";
  const status = add(mapCard, "p", "", "muted");
  status.setAttribute("role", "status");
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const payload = {};
    for (const [k, inp] of Object.entries(inputs)) payload[k] = inp.value.trim();
    try {
      await call("intelligence/configure_telemetry", { telemetry_map: payload });
      if (signal?.aborted) return;
      status.textContent = t("Zapisano mapowanie licznika.", "Meter mapping saved.");
      if (refresh) refresh();
    } catch {
      if (!signal?.aborted) status.textContent = t("Nieprawidłowy identyfikator encji sensor.*", "Invalid sensor.* entity ID.");
    }
  };
}
