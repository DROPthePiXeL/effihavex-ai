// Read-only Thermal Intelligence with outdoor sensor suggestions & SVG heat-loss curve (WP11).
import { renderThermalCurveSvg } from "./charts.js";

export async function mount({ root, call, signal, lang, refresh }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  const data = await call("intelligence/thermal_intelligence");
  if (signal?.aborted) return;
  root.replaceChildren();

  const card = add(root, "section", "", "card compact");
  add(card, "h2", t("Analiza cieplna budynku", "Building thermal intelligence"));
  add(card, "p", t(
    "Wersja rozwojowa nie steruje pompą ciepła. Krzywa strat pokazuje szacowane zapotrzebowanie przy braku kalibracji.",
    "Development builds do not control heat pumps. The heat-loss curve shows an uncalibrated steady-state estimate.",
  ), "muted");

  const dl = add(card, "dl", "", "diff");
  const rows = [
    [t("Status", "Status"), data?.status === "ready" ? t("Gotowy", "Ready") : t("Brak czujnika temperatury zewnętrznej", "No outdoor temperature sensor")],
    [t("Źródło temp. zewnętrznej", "Outdoor temp source"), data?.outdoor_source_entity_id || t("Nie wybrano", "Not selected")],
    [t("Temperatura zewnętrzna", "Outdoor temperature"), data?.outdoor_temp_c != null ? `${data.outdoor_temp_c} °C` : "—"],
    [t("Temperatura zadana", "Indoor setpoint"), data?.indoor_setpoint_c != null ? `${data.indoor_setpoint_c} °C` : "—"],
    [t("Szacowane zapotrzebowanie cieplne", "Estimated heat demand"), data?.estimated_heat_demand_kw != null ? `${data.estimated_heat_demand_kw} kW` : "—"],
    [t("Sterowanie fizyczne", "Physical control"), t("Wyłączone", "Disabled")],
  ];
  for (const [label, value] of rows) {
    const row = add(dl, "div");
    add(row, "dt", label);
    add(row, "dd", value);
  }

  // Outdoor temperature source suggestions picker.
  const cands = Array.isArray(data?.outdoor_temp_candidates) ? data.outdoor_temp_candidates : [];
  const pickCard = add(root, "section", "", "card compact");
  add(pickCard, "h3", t("Źródło temperatury zewnętrznej", "Outdoor temperature source"));
  if (cands.length) {
    const row = add(pickCard, "div", "", "ehx-rel-toolbar");
    const sel = add(row, "select");
    for (const c of cands) {
      const valTxt = c.value != null ? ` (${c.value} ${c.unit || "°C"})` : "";
      sel.add(new Option(`${c.name} · ${c.entity_id}${valTxt}`, c.entity_id));
    }
    if (data?.outdoor_source_entity_id) sel.value = data.outdoor_source_entity_id;
    const msg = add(pickCard, "p", "", "muted");
    msg.setAttribute("role", "status");
    const saveBtn = add(row, "button", t("Zapisz źródło", "Save source"), "primary");
    saveBtn.type = "button";
    saveBtn.onclick = async () => {
      try {
        await call("intelligence/configure_telemetry", { telemetry_map: { outdoor_temp_entity_id: sel.value } });
        if (signal?.aborted) return;
        msg.textContent = t("Zapisano źródło temperatury zewnętrznej.", "Outdoor temperature source saved.");
        if (refresh) refresh();
      } catch {
        msg.textContent = t("Nie udało się zapisać źródła.", "Could not save outdoor source.");
      }
    };
  } else {
    add(pickCard, "p", t(
      "Nie wykryto encji pogodowej (weather.*) ani czujnika temperatury zewnętrznej.",
      "No weather.* entity or outdoor temperature sensor detected.",
    ), "muted");
  }

  // SVG heat-loss curve.
  const curvePts = Array.isArray(data?.thermal_curve) ? data.thermal_curve : [];
  if (curvePts.length >= 2) {
    const curveCard = add(root, "section", "", "card compact");
    add(curveCard, "h3", t("Krzywa zapotrzebowania na ciepło (estymacja)", "Heat-loss demand curve (estimated)"));
    curveCard.append(renderThermalCurveSvg({ points: curvePts, outdoorTempC: data?.outdoor_temp_c, lang }));
  }

  const models = Array.isArray(data?.models_available) ? data.models_available : [];
  if (models.length) {
    const modelCard = add(root, "section", "", "card compact");
    add(modelCard, "h3", t("Dostępne modele termiczne", "Available thermal models"));
    const grid = add(modelCard, "div", "", "feature-grid");
    for (const model of models) {
      const box = add(grid, "article", "", "card compact");
      add(box, "strong", String(model.id).toUpperCase());
      add(box, "p", model.status === "baseline_validated"
        ? t("Bazowy (zweryfikowany symulacyjnie)", "Baseline (simulation validated)")
        : t("Opcjonalny (eksperymentalny)", "Optional (experimental)"));
      add(box, "p", model.id === "1r1c"
        ? t("Jednostrefowy model cieplny budynku (S2).", "Single-zone building thermal model (S2).")
        : t("Model dwupojemnościowy: powietrze + wylewka podłogowa.", "Two-node model: indoor air + floor slab."), "muted");
    }
  }
}
