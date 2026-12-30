// Read-only Battery Health, BMS telemetry provenance, and optional sensor mapping view.
export async function mount({ root, call, signal, lang, refresh }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    parent.append(el);
    return el;
  };
  const data = await call("intelligence/battery_health");
  if (signal?.aborted) return;
  root.replaceChildren();

  const card = add(root, "section", "", "card compact");
  add(card, "h2", t("Stan akumulatora i koszt zużycia", "Battery health & wear economics"));
  add(
    card,
    "p",
    t(
      "Moduł wyłącznie do odczytu. Rozróżnia wartości zmierzone, raportowane przez BMS, szacowane i niedostępne.",
      "Read-only view. Distinguishes measured, BMS-reported, model-estimated, and unavailable values.",
    ),
    "muted",
  );

  const provLabels = {
    measured: t("Zmierzone", "Measured"),
    reported: t("Raportowane (BMS)", "Reported (BMS)"),
    estimated: t("Szacowane", "Estimated"),
    unavailable: t("Niedostępne", "Unavailable"),
  };

  if (data?.status !== "ready") {
    add(
      card,
      "p",
      t(
        "Brak skonfigurowanej pojemności akumulatora. Uzupełnij pojemność (kWh) w Ustawieniach.",
        "Battery capacity is not configured. Enter battery capacity (kWh) in Settings.",
      ),
    );
  } else {
    const sohSources = {
      bms_reported: t("Raportowany przez BMS", "BMS-reported"),
      measured_capacity: t("Zmierzona pojemność", "Measured capacity"),
      model_estimated: t("Szacunek modelowy", "Model-estimated"),
      unavailable: t("Niedostępny", "Unavailable"),
    };
    const grid = add(card, "dl", "", "diff");
    const rows = [
      [t("Chemia", "Chemistry"), String(data.chemistry || "—").toUpperCase()],
      [t("Pojemność nominalna", "Nominal capacity"), `${data.nominal_capacity_kwh} kWh`],
      [t("Równoważne pełne cykle (EFC)", "Equivalent full cycles (EFC)"), String(data.equivalent_full_cycles ?? "0")],
      [t("Przepływ ładowania / rozładowania", "Charge / discharge throughput"), `${data.charge_throughput_kwh} / ${data.discharge_throughput_kwh} kWh`],
      [t("SOH", "SOH"), data.soh_percent != null ? `${data.soh_percent}%` : t("Brak danych", "Unavailable")],
      [t("Źródło SOH", "SOH provenance"), sohSources[data.soh_source] || String(data.soh_source || "—")],
      [t("Szacowany koszt degradacji", "Estimated wear cost"), `${data.wear_cost_per_kwh} PLN/kWh`],
      [
        t("Opłacalność cyklu arbitrażu", "Arbitrage cycle economics"),
        data.cycle_economical == null
          ? "—"
          : data.cycle_economical
            ? t("Korzystny ekonomicznie", "Economically justified")
            : t("Nieopłacalny przy bieżących założeniach", "Unjustified under current assumptions"),
      ],
    ];
    if (data.estimated_remaining_cycles != null) {
      rows.push([t("Szacowane pozostałe cykle", "Estimated remaining cycles"), String(data.estimated_remaining_cycles)]);
    }
    for (const [label, value] of rows) {
      const row = add(grid, "div");
      add(row, "dt", label);
      add(row, "dd", value);
    }
    if (data.uncertainty_note) add(card, "p", String(data.uncertainty_note), "muted");
  }

  const bms = data?.bms_telemetry;
  if (bms && bms.values) {
    const bmsCard = add(root, "section", "", "card compact");
    add(bmsCard, "h3", t("Telemetria BMS (pochodzenie danych)", "BMS telemetry (provenance)"));
    const fields = [
      ["soc_pct", "SOC", "%"],
      ["bms_soh_pct", "SOH (BMS)", "%"],
      ["voltage_v", t("Napięcie", "Voltage"), "V"],
      ["current_a", t("Prąd", "Current"), "A"],
      ["power_kw", t("Moc", "Power"), "kW"],
      ["temperature_c", t("Temperatura", "Temperature"), "°C"],
      ["cycle_count", t("Liczba cykli", "Cycle count"), ""],
      ["available_capacity_kwh", t("Dostępna pojemność", "Available capacity"), "kWh"],
      ["charge_limit_kw", t("Limit ładowania", "Charge limit"), "kW"],
      ["discharge_limit_kw", t("Limit rozładowania", "Discharge limit"), "kW"],
    ];
    const dl = add(bmsCard, "dl", "", "diff");
    for (const [key, label, unit] of fields) {
      const val = bms.values[key];
      const prov = provLabels[bms.provenance?.[key] || "unavailable"] || "—";
      const row = add(dl, "div");
      add(row, "dt", label);
      add(row, "dd", val != null ? `${val}${unit ? " " + unit : ""} · ${prov}` : `— · ${prov}`);
    }
  }

  const mapCard = add(root, "section", "", "card compact");
  add(mapCard, "h3", t("Opcjonalne mapowanie encji BMS", "Optional BMS sensor mapping"));
  const form = add(mapCard, "form", "", "feature-grid");
  const current = data?.telemetry_map || {};
  const inputs = {};
  for (const [key, label] of [
    ["soc_pct", "SOC (%)"],
    ["bms_soh_pct", "SOH (%)"],
    ["voltage_v", t("Napięcie (V)", "Voltage (V)")],
    ["current_a", t("Prąd (A)", "Current (A)")],
    ["temperature_c", t("Temperatura (°C)", "Temperature (°C)")],
    ["cycle_count", t("Cykle", "Cycles")],
  ]) {
    const lbl = add(form, "label", label);
    const inp = document.createElement("input");
    inp.type = "text";
    inp.placeholder = "sensor.bms_...";
    inp.value = current[key] || "";
    lbl.append(inp);
    inputs[key] = inp;
  }
  const save = add(form, "button", t("Zapisz mapowanie BMS", "Save BMS mapping"), "primary");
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
      status.textContent = t("Zapisano mapowanie BMS.", "BMS mapping saved.");
      if (refresh) refresh();
    } catch {
      if (!signal?.aborted) status.textContent = t("Nieprawidłowy identyfikator encji sensor.*", "Invalid sensor.* entity ID.");
    }
  };
}
