// Health & Multi-Utility Hub (Water, Gas/Fuel, Comfort, Lighting, Anomalies, Unified Recommendations & What-If).
import { renderComparisonBarsSvg, renderFuelTopologySvg, renderHydraulicTopologySvg, renderParetoSvg, renderUtilityBreakdownSvg } from "./charts.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  try {
    data = await call("building/dashboard");
  } catch {
    root.textContent = t("Centrum stanu budynku jest chwilowo niedostępne.", "Building health center is temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;

  let whatIfResult = null;
  const req = { heating_setpoint_delta_c: 0, insulation_improvement_pct: 0, water_saving_pct: 0, dhw_temp_delta_c: 0 };
  const prefState = {
    preset: data.preferences?.preset || "balanced",
    cost_savings: Number(data.preferences?.weights?.cost_savings ?? 0.30),
    comfort: Number(data.preferences?.weights?.comfort ?? 0.25),
    efficiency: Number(data.preferences?.weights?.efficiency ?? 0.20),
    environmental: Number(data.preferences?.weights?.environmental ?? 0.15),
    lifetime: Number(data.preferences?.weights?.lifetime ?? 0.10),
  };
  let comfortMode = data.comfort_profile?.mode || "occupied";
  let prefMsg = "";

  async function runWhatIf() {
    try {
      whatIfResult = await call("building/what_if", { request: req });
    } catch {
      whatIfResult = null;
    }
    if (!signal?.aborted) draw();
  }

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    add(top, "h2", t("Centrum zdrowia i mediów budynku", "Building Health & Multi-Utility Center"));
    add(top, "p", t(
      "Monitorowanie wody, gazu, komfortu, oświetlenia i anomalii. Wyraźnie rozróżniamy obserwację, hipotezę i potwierdzoną diagnozę.",
      "Water, gas, comfort, lighting, and anomaly monitoring. Observations, hypotheses, and confirmed diagnoses are kept distinct.",
    ), "muted");

    const grid = add(top, "div", "", "ehx-grid-cards");
    const wCard = add(grid, "div", "", "ehx-kpi-card");
    add(wCard, "strong", t("Woda", "Water"));
    add(wCard, "span", data.water ? `${Number(data.water.daily_avg_m3).toFixed(3)} m³/d` : t("Nie skonfigurowano", "Not configured"), "muted");
    if (data.water?.leak_status === "suspected_leak_indicator") add(wCard, "span", t("Podejrzenie wycieku", "Possible leak"), "ehx-badge");

    const gCard = add(grid, "div", "", "ehx-kpi-card");
    add(gCard, "strong", t("Gaz / paliwa", "Gas / fuels"));
    add(gCard, "span", data.gas?.volume_m3 != null ? `${Number(data.gas.volume_m3).toFixed(2)} m³` : t("Nie skonfigurowano", "Not configured"), "muted");

    const cCard = add(grid, "div", "", "ehx-kpi-card");
    add(cCard, "strong", t("Komfort", "Comfort"));
    add(cCard, "span", data.comfort?.score != null ? `${Number(data.comfort.score).toFixed(0)} / 100` : t("Brak czujników", "No sensors"), "muted");

    const lCard = add(grid, "div", "", "ehx-kpi-card");
    add(lCard, "strong", t("Oświetlenie i urządzenia", "Lighting & devices"));
    add(lCard, "span", `${data.lighting_and_devices?.flexible_devices_count ?? 0} ${t("elastycznych", "flexible")}`, "muted");

    // Multi-domain What-If sliders.
    const wf = add(root, "section", "", "card compact");
    add(wf, "h3", t("Symulacja What-If wielu mediów", "Multi-domain What-If simulation"));
    const controls = add(wf, "div", "", "feature-grid");
    const slider = (label, key, min, max, step) => {
      const l = add(controls, "label", `${label}: ${req[key]}`);
      const i = add(l, "input");
      i.type = "range"; i.min = min; i.max = max; i.step = step; i.value = req[key];
      i.oninput = () => { req[key] = Number(i.value); l.firstChild.textContent = `${label}: ${req[key]}`; };
    };
    slider(t("Temperatura (°C)", "Temp delta (°C)"), "heating_setpoint_delta_c", -3, 3, 0.5);
    slider(t("Poprawa izolacji (%)", "Insulation gain (%)"), "insulation_improvement_pct", 0, 50, 5);
    slider(t("Temperatura CWU (°C)", "DHW delta (°C)"), "dhw_temp_delta_c", -5, 5, 1);
    slider(t("Oszczędność wody (%)", "Water saving (%)"), "water_saving_pct", 0, 40, 5);
    const runBtn = add(wf, "button", t("Oblicz scenariusz", "Simulate scenario"), "primary");
    runBtn.type = "button";
    runBtn.onclick = runWhatIf;

    if (whatIfResult) {
      const b = whatIfResult.baseline || {};
      const s = whatIfResult.simulated || {};
      wf.append(renderComparisonBarsSvg({
        items: [
          { label: t("Bazowy koszt / rok", "Baseline / year"), value: Number(b.total_pln || 0), provenance: "measured" },
          { label: t("Symulacja / rok", "Simulated / year"), value: Number(s.total_pln || 0), provenance: "simulated" },
          { label: t("Ogrzewanie (sym.)", "Heating (sim.)"), value: Number(s.heating_pln || 0), provenance: "simulated" },
          { label: t("Woda (sym.)", "Water (sim.)"), value: Number(s.water_pln || 0), provenance: "estimated" },
        ],
        unit: "PLN",
        lang,
      }));
      if (whatIfResult.disclaimer) add(wf, "p", String(whatIfResult.disclaimer), "muted");
    }

    // WP13 Optimization Preferences (5 sliders + presets) & Comfort Profile selector.
    const prefCard = add(root, "section", "", "card compact");
    add(prefCard, "h3", t("Priorytety optymalizacji i profil komfortu", "Optimization Priorities & Comfort Profile"));
    const pRow = add(prefCard, "div", "", "ehx-chip-row");
    for (const [id, lbl] of [
      ["balanced", t("Zrównoważony", "Balanced")],
      ["economy", t("Ekonomia", "Economy")],
      ["comfort", t("Komfort", "Comfort")],
      ["eco", t("Eko", "Eco")],
    ]) {
      const btn = add(pRow, "button", lbl, prefState.preset === id ? "primary" : "");
      btn.type = "button";
      btn.onclick = async () => {
        prefState.preset = id;
        const res = await call("building/objectives", {
          objectives: {
            preset: data.objectives?.preset || "automatic_adaptive",
            hard_constraints: data.objectives?.hard_constraints || {},
            preferences: { preset: id },
            comfort_profile: { mode: comfortMode },
          },
        }).catch(() => null);
        if (signal?.aborted) return;
        if (res?.preferences?.weights) Object.assign(prefState, res.preferences.weights);
        prefMsg = t(`Zapisano preset: ${id}`, `Saved preset: ${id}`);
        draw();
      };
    }
    const sGrid = add(prefCard, "div", "", "feature-grid");
    const pSlider = (label, key) => {
      const l = add(sGrid, "label", `${label}: ${Math.round(prefState[key] * 100)}%`);
      const i = add(l, "input");
      i.type = "range"; i.min = 0; i.max = 1; i.step = 0.05; i.value = prefState[key];
      i.oninput = () => {
        prefState.preset = "custom";
        prefState[key] = Number(i.value);
        l.firstChild.textContent = `${label}: ${Math.round(prefState[key] * 100)}%`;
      };
    };
    pSlider(t("Koszt", "Cost savings"), "cost_savings");
    pSlider(t("Komfort", "Comfort"), "comfort");
    pSlider(t("Efektywność", "Efficiency"), "efficiency");
    pSlider(t("Środowisko", "Environmental"), "environmental");
    pSlider(t("Trwałość sprzętu", "Equipment lifetime"), "lifetime");
    const cmLbl = add(sGrid, "label", t("Profil komfortu", "Comfort profile"));
    const cmSel = add(cmLbl, "select");
    for (const [m, pl, en] of [
      ["occupied", "Obecność", "Occupied"],
      ["unoccupied", "Brak obecności", "Unoccupied"],
      ["night", "Noc", "Night"],
      ["away", "Poza domem", "Away"],
      ["holiday", "Urlop", "Holiday"],
      ["custom", "Własny", "Custom"],
    ]) {
      cmSel.add(new Option(t(pl, en), m));
    }
    cmSel.value = comfortMode;
    cmSel.onchange = () => { comfortMode = cmSel.value; };
    const savePrefBtn = add(prefCard, "button", t("Zapisz preferencje", "Save preferences"), "primary");
    savePrefBtn.type = "button";
    savePrefBtn.onclick = async () => {
      try {
        await call("building/objectives", {
          objectives: {
            preset: data.objectives?.preset || "automatic_adaptive",
            hard_constraints: data.objectives?.hard_constraints || {},
            preferences: {
              preset: prefState.preset,
              weights: {
                cost_savings: prefState.cost_savings,
                comfort: prefState.comfort,
                efficiency: prefState.efficiency,
                environmental: prefState.environmental,
                lifetime: prefState.lifetime,
              },
            },
            comfort_profile: { mode: comfortMode },
          },
        });
        if (!signal?.aborted) { prefMsg = t("Zapisano preferencje.", "Preferences saved."); draw(); }
      } catch {
        if (!signal?.aborted) { prefMsg = t("Błąd zapisu preferencji.", "Could not save preferences."); draw(); }
      }
    };
    if (prefMsg) add(prefCard, "p", prefMsg, "muted");

    // Multi-utility hierarchy breakdown chart (no double counting).
    const uCard = add(root, "section", "", "card compact");
    add(uCard, "h3", t("Zużycie mediów (bez podwójnego zliczania)", "Multi-utility usage (double-count safe)"));
    uCard.append(renderUtilityBreakdownSvg({ utilities: data.multi_utility_hierarchy?.utilities || {}, lang }));
    const dGrid = add(root, "div", "", "two-column ehx-expert-only");
    const hBox = add(dGrid, "section", "", "card compact");
    const hHead = add(hBox, "div", "", "section-head");
    add(hHead, "h3", t("Topologia hydrauliczna i CWU", "Hydraulic & DHW Topology"));
    add(hHead, "span", t("Schemat statyczny", "Static schematic"), "ehx-badge");
    hBox.append(renderHydraulicTopologySvg({ lang }));
    const fBox = add(dGrid, "section", "", "card compact");
    const fHead = add(fBox, "div", "", "section-head");
    add(fHead, "h3", t("Topologia paliwa i zabezpieczeń", "Fuel & Combustion Safety"));
    add(fHead, "span", t("Schemat statyczny", "Static schematic"), "ehx-badge");
    fBox.append(renderFuelTopologySvg({ lang }));
    const pBox = add(root, "section", "", "card compact ehx-expert-only");
    add(pBox, "h3", t("Kompromis koszt vs. komfort (Pareto)", "Cost vs. Comfort Pareto Trade-Off"));
    const paretoStrategies = Array.isArray(data.pareto_strategies) && data.pareto_strategies.length
      ? data.pareto_strategies
      : [];
    if (paretoStrategies.length) {
      pBox.append(renderParetoSvg({ strategies: paretoStrategies, lang }));
    } else {
      add(pBox, "p", t(
        "Brak wyliczonych kandydatów Pareto z optymalizatora.",
        "No optimizer Pareto candidates computed yet.",
      ), "muted");
    }
  }

  draw();
}
