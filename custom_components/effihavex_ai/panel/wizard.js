// 7-stage resumable Building Onboarding Wizard (WP11) with full PL/EN localization via i18n.js.
import {
  labelBuildingType,
  labelCategory,
  labelDataState,
  labelMissingItem,
  labelReadiness,
  labelCapability,
  labelUtility,
} from "./i18n.js";

export async function mount({ root, call, signal, lang, navigate }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  const stepLabels = [
    t("1. Budynek", "1. Building"),
    t("2. Instalacje", "2. Installations"),
    t("3. Mapowanie", "3. Mapping"),
    t("4. Parametry", "4. Parameters"),
    t("5. Taryfy i koszty", "5. Costs"),
    t("6. Komfort i cele", "6. Goals"),
    t("7. Gotowość", "7. Readiness"),
  ];

  let buildingData = null;
  let discoveryData = null;
  let dashData = null;
  let tariffData = null;
  try {
    [buildingData, discoveryData, dashData, tariffData] = await Promise.all([
      call("building/get_model").catch(() => null),
      call("building/discover").catch(() => null),
      call("building/dashboard").catch(() => null),
      call("tariff/dashboard").catch(() => null),
    ]);
  } catch {
    // Graceful degraded wizard if backend is busy.
  }
  if (signal?.aborted) return;

  const model = buildingData?.model
    ? JSON.parse(JSON.stringify(buildingData.model))
    : {
      schema_version: 1,
      profile: {
        building_id: "home",
        name: t("Mój budynek", "My building"),
        building_type: "detached_house",
        heating_type: "unknown",
        utilities: ["electricity"],
        floor_area_m2: null,
        heated_area_m2: null,
        construction_year: null,
        insulation_level: "unknown",
      },
      floors: [],
      rooms: [],
      zones: [],
      devices: [],
      relationships: [],
    };
  let step = Math.max(0, Math.min(6, Number(buildingData?.wizard?.step || 0)));
  let objectives = buildingData?.objectives || {
    preset: "automatic_adaptive",
    hard_constraints: { min_indoor_temp_c: 19, max_indoor_temp_c: 24, min_battery_reserve_pct: 20 },
  };
  let searchText = "";
  let statusMessage = "";

  async function refreshDiscoveryAndMerge(confirmIds = null) {
    statusMessage = t("Skanowanie rejestrów Home Assistant…", "Scanning Home Assistant registries…");
    draw();
    try {
      const res = await call("building/apply_discovery", {
        confirm_device_ids: confirmIds || undefined,
        include_suggested_relationships: true,
      });
      if (signal?.aborted) return;
      if (res?.model) {
        model.floors = res.model.floors || [];
        model.rooms = res.model.rooms || [];
        model.devices = res.model.devices || [];
        model.relationships = res.model.relationships || [];
      }
      const s = res?.stats || {};
      statusMessage = t(
        `Dodano: ${s.devices_added ?? 0} urządzeń, ${s.relationships_added ?? 0} relacji (zachowano potwierdzone: ${s.devices_preserved_confirmed ?? 0}).`,
        `Added: ${s.devices_added ?? 0} devices, ${s.relationships_added ?? 0} links (confirmed preserved: ${s.devices_preserved_confirmed ?? 0}).`,
      );
      dashData = await call("building/dashboard").catch(() => dashData);
    } catch {
      statusMessage = t("Nie udało się zastosować wyników wykrywania.", "Could not apply discovery results.");
    }
    if (!signal?.aborted) draw();
  }

  async function save(completed = false) {
    statusMessage = t("Zapisywanie…", "Saving…");
    draw();
    try {
      await call("building/save_model", { model, wizard: { step, completed } });
      await call("building/objectives", { objectives });
      dashData = await call("building/dashboard").catch(() => dashData);
      statusMessage = completed
        ? t("Konfiguracja budynku zapisana (tryb doradczy, bez sterowania fizycznego).", "Building configuration saved (advisory-only, no physical control).")
        : t("Postęp kreatora zapisany.", "Wizard progress saved.");
    } catch {
      statusMessage = t("Nie udało się zapisać zmian.", "Could not save changes.");
    }
    if (!signal?.aborted) draw();
  }

  function addManualDevice(category) {
    const idx = model.devices.length + 1;
    const id = `${category.slice(0, 8)}_${idx}`;
    model.devices.push({
      device_id: id,
      name: `${labelCategory(category, lang)} #${idx}`,
      category,
      enabled: true,
      confirmed: true,
      scope: "user_confirmed",
      room_id: model.rooms[0]?.room_id || null,
      capabilities: category === "flexible_appliance" ? ["measure", "flexible_load"] : ["measure"],
      entity_bindings: {},
      nominal_specs: {},
      provenance: "user_configured",
      verification_status: "user_confirmed",
    });
    const relType = category === "electricity_meter" || category === "pv_inverter" ? "supplies_electricity"
      : category === "water_meter" ? "supplies_water"
        : category === "heat_pump_hvac" || category === "gas_boiler" || category === "gas_meter" ? "supplies_heat"
          : category === "battery_storage" ? "stores_energy_for"
            : "located_in";
    const medium = category === "water_meter" ? "water"
      : category === "gas_meter" || category === "gas_boiler" ? "gas"
        : category === "heat_pump_hvac" ? "heat"
          : "electricity";
    model.relationships.push({
      rel_id: `rel_${id}_${idx}`,
      source_id: id,
      target_id: model.profile.building_id,
      relation: relType,
      medium,
      evidence: "physical_configured",
      confirmed: true,
    });
  }

  function draw() {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact");
    add(card, "h2", t("Kreator konfiguracji budynku", "Building Setup Wizard"));
    add(card, "p", t(
      "Automatyczne wykrywanie → Przegląd instalacji → Potwierdzenie encji → Parametry → Koszty → Cele → Gotowość modułów. PV, bateria i pompa ciepła są opcjonalne.",
      "Auto-discovery → Review installations → Confirm entities → Parameters → Costs → Goals → Module readiness. PV, battery, and heat pump are optional.",
    ), "muted");

    const bar = add(card, "div", "", "wizard-steps");
    stepLabels.forEach((lbl, idx) => {
      const btn = add(bar, "button", lbl, idx === step ? "primary" : "");
      btn.type = "button";
      btn.setAttribute("aria-current", idx === step ? "step" : "false");
      btn.onclick = () => { step = idx; draw(); };
    });

    if (statusMessage) {
      const msg = add(card, "p", statusMessage, "feedback");
      msg.setAttribute("role", "status");
    }

    const body = add(card, "div", "", "body");
    const rep = discoveryData?.report || {};

    if (step === 0) {
      const grid = add(body, "div", "", "feature-grid");
      const nameIn = add(add(grid, "label", t("Nazwa budynku", "Building name")), "input");
      nameIn.value = model.profile.name || "";
      nameIn.oninput = () => { model.profile.name = nameIn.value; };

      const typeSel = add(add(grid, "label", t("Typ budynku", "Building type")), "select");
      for (const val of ["detached_house", "semi_detached", "terraced", "apartment", "small_commercial", "unknown"]) {
        typeSel.add(new Option(labelBuildingType(val, lang), val));
      }
      typeSel.value = model.profile.building_type || "detached_house";
      typeSel.onchange = () => { model.profile.building_type = typeSel.value; };

      const heatSel = add(add(grid, "label", t("Główne źródło ciepła", "Primary heating")), "select");
      for (const [val, lbl] of [
        ["unknown", t("Nieznane / pomiń", "Unknown / skip")],
        ["heat_pump", t("Pompa ciepła", "Heat pump")],
        ["gas_boiler", t("Kocioł gazowy", "Gas boiler")],
        ["district_heat", t("Ciepło sieciowe", "District heating")],
        ["electric", t("Elektryczne", "Electric")],
        ["pellet_biomass", t("Pellet / biomasa", "Pellet / biomass")],
        ["hybrid", t("Hybrydowe", "Hybrid")],
      ]) heatSel.add(new Option(lbl, val));
      heatSel.value = model.profile.heating_type || "unknown";
      heatSel.onchange = () => { model.profile.heating_type = heatSel.value; };

      add(body, "h3", t("Aktywne media w budynku", "Active building utilities"));
      const chips = add(body, "div", "", "ehx-chip-row");
      const utilSet = new Set(model.profile.utilities || ["electricity"]);
      for (const code of ["electricity", "water", "gas", "thermal", "solar_pv", "air_ventilation"]) {
        const l = add(chips, "label", "", "ehx-badge");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = utilSet.has(code);
        cb.onchange = () => {
          if (cb.checked) utilSet.add(code); else utilSet.delete(code);
          model.profile.utilities = Array.from(utilSet);
        };
        l.prepend(cb);
        l.append(document.createTextNode(` ${labelUtility(code, lang)}`));
      }

      const summary = add(body, "div", "", "ehx-grid-cards");
      for (const [lbl, val] of [
        [t("Wykryte piętra / pokoje", "Detected floors / rooms"), `${rep.floors_found ?? (discoveryData?.floors || []).length} / ${rep.rooms_found ?? (discoveryData?.rooms || []).length}`],
        [t("Wykryte urządzenia", "Detected devices"), String(rep.devices_found ?? (discoveryData?.devices || []).length)],
        [t("Sugerowane relacje", "Suggested links"), String(rep.relationships_suggested ?? (discoveryData?.suggested_relationships || []).length)],
        [t("Czujniki wirtualne", "Standalone entities"), String(rep.standalone_entities_found ?? 0)],
      ]) {
        const c = add(summary, "div", "", "ehx-kpi-card");
        add(c, "span", lbl, "muted");
        add(c, "strong", val);
      }
      const importBtn = add(body, "button", t("Importuj wykryte piętra, pokoje, urządzenia i relacje", "Import detected floors, rooms, devices & links"), "primary");
      importBtn.type = "button";
      importBtn.onclick = () => refreshDiscoveryAndMerge();
    } else if (step === 1) {
      add(body, "p", t(
        "Potwierdź urządzenia faktycznie zainstalowane w tym budynku. Profile kompatybilności nigdy nie są dodawane automatycznie.",
        "Confirm devices actually installed in this building. Compatibility profiles are never auto-added.",
      ), "muted");
      const addRow = add(body, "div", "", "ehx-chip-row");
      for (const cat of ["electricity_meter", "pv_inverter", "battery_storage", "heat_pump_hvac", "gas_boiler", "water_meter", "gas_meter", "ventilation", "comfort_room", "lighting_zone", "ev_charger", "flexible_appliance"]) {
        const b = add(addRow, "button", `+ ${labelCategory(cat, lang)}`);
        b.type = "button";
        b.onclick = () => { addManualDevice(cat); draw(); };
      }
      const grid = add(body, "div", "", "ehx-grid-cards");
      for (const dev of model.devices) {
        const c = add(grid, "article", "", "ehx-kpi-card");
        add(c, "strong", dev.name);
        add(c, "span", labelCategory(dev.category, lang), "muted");
        add(c, "span", dev.confirmed ? t("Potwierdzone", "Confirmed") : t("Wymaga potwierdzenia", "Needs confirmation"), "ehx-badge");
        const btns = add(c, "div", "", "ehx-chip-row");
        if (!dev.confirmed) {
          const okBtn = add(btns, "button", t("Potwierdź", "Confirm"), "primary");
          okBtn.type = "button";
          okBtn.onclick = () => { dev.confirmed = true; dev.scope = "user_confirmed"; dev.verification_status = "user_confirmed"; draw(); };
        }
        const rm = add(btns, "button", t("Usuń", "Remove"));
        rm.type = "button";
        rm.onclick = () => {
          model.devices = model.devices.filter((x) => x.device_id !== dev.device_id);
          model.relationships = model.relationships.filter((r) => r.source_id !== dev.device_id && r.target_id !== dev.device_id);
          draw();
        };
      }
      if (!model.devices.length) add(body, "p", t("Brak dodanych urządzeń. Wróć do etapu 1 lub dodaj instalację powyżej.", "No devices added yet. Use Stage 1 discovery or add one above."), "muted");
    } else if (step === 2) {
      const searchIn = add(add(body, "label", t("Filtruj kandydatów", "Filter candidates")), "input");
      searchIn.type = "search";
      searchIn.placeholder = t("szukaj nazwy, jednostki lub encji…", "search name, unit or entity…");
      searchIn.value = searchText;
      searchIn.oninput = () => { searchText = searchIn.value.toLowerCase(); draw(); };
      const cands = (discoveryData?.installations || []).flatMap((g) =>
        (g.candidates || []).map((c) => ({ ...c, category: g.category, ambiguous: g.ambiguous })));
      const filtered = searchText
        ? cands.filter((c) => `${c.entity_id} ${c.name} ${c.unit} ${c.category}`.toLowerCase().includes(searchText))
        : cands;
      const list = add(body, "div", "", "ehx-grid-cards");
      for (const cand of filtered.slice(0, 18)) {
        const item = add(list, "article", "", "ehx-kpi-card");
        add(item, "strong", cand.name || cand.entity_id);
        add(item, "span", `${labelCategory(cand.category, lang)} · ${cand.unit || "—"}`, "muted");
        add(item, "small", cand.entity_id, "muted");
        add(item, "span", cand.ambiguous
          ? t("Niejednoznaczny — wybierz ręcznie", "Ambiguous — select manually")
          : labelDataState(cand.data_state || (cand.data_available ? "valid_measurement" : "unavailable"), lang), "ehx-badge");
        if (Array.isArray(cand.evidence) && cand.evidence.length) add(item, "small", cand.evidence.join(", "), "muted");
      }
      if (!filtered.length) add(body, "p", t("Brak pasujących kandydatów.", "No matching candidates."), "muted");
    } else if (step === 3) {
      add(body, "p", t(
        "Uzupełnij wyłącznie parametry niemożliwe do wykrycia. Pola nieznane mogą pozostać puste — nigdy nie podstawiamy danych referencyjnych.",
        "Enter only parameters that cannot be auto-detected. Leave unknown fields blank — reference fixtures are never substituted.",
      ), "muted");
      const areaIn = add(add(body, "label", t("Powierzchnia budynku (m², opcjonalne)", "Building floor area (m², optional)")), "input");
      areaIn.type = "number"; areaIn.min = "0"; areaIn.value = model.profile.floor_area_m2 ?? "";
      areaIn.oninput = () => { model.profile.floor_area_m2 = areaIn.value === "" ? null : Number(areaIn.value); };
      for (const dev of model.devices.filter((d) => ["pv_inverter", "battery_storage", "heat_pump_hvac", "ev_charger"].includes(d.category))) {
        const row = add(body, "div", "", "ehx-kpi-card");
        add(row, "strong", `${dev.name} (${labelCategory(dev.category, lang)})`);
        const g = add(row, "div", "", "feature-grid");
        if (dev.category === "pv_inverter") {
          const dc = add(add(g, "label", t("Moc DC (kWp)", "DC capacity (kWp)")), "input");
          dc.type = "number"; dc.step = "0.05"; dc.value = dev.dc_capacity_kwp ?? "";
          dc.oninput = () => { dev.dc_capacity_kwp = dc.value === "" ? null : Number(dc.value); };
          const ac = add(add(g, "label", t("Limit AC falownika (kW)", "Inverter AC limit (kW)")), "input");
          ac.type = "number"; ac.step = "0.1"; ac.value = dev.ac_limit_kw ?? "";
          ac.oninput = () => { dev.ac_limit_kw = ac.value === "" ? null : Number(ac.value); };
        }
        if (dev.category === "battery_storage") {
          const cap = add(add(g, "label", t("Pojemność użytkowa (kWh)", "Usable capacity (kWh)")), "input");
          cap.type = "number"; cap.step = "0.1"; cap.value = dev.capacity_configured ?? "";
          cap.oninput = () => { dev.capacity_configured = cap.value === "" ? null : Number(cap.value); };
        }
        if (dev.category === "heat_pump_hvac") {
          const tank = add(add(g, "label", t("Pojemność CWU (L)", "DHW tank volume (L)")), "input");
          tank.type = "number"; tank.step = "10"; tank.value = dev.tank_volume_l ?? "";
          tank.oninput = () => { dev.tank_volume_l = tank.value === "" ? null : Number(tank.value); };
        }
      }
    } else if (step === 4) {
      const utils = new Set(model.profile.utilities || ["electricity"]);
      const activeId = tariffData?.settings?.active_profile_id;
      const activeProfile = (tariffData?.settings?.profiles || []).find((p) => p.id === activeId);
      add(body, "p", activeProfile
        ? t(`Aktywna taryfa energii: ${activeProfile.name} (${activeProfile.currency}).`, `Active electricity tariff: ${activeProfile.name} (${activeProfile.currency}).`)
        : t("Brak aktywnej taryfy prądu — ustaw ją w zakładce Taryfy.", "No active electricity tariff — configure it in Tariffs."));
      if (utils.has("water")) add(body, "p", t("Rozliczanie wody i ścieków aktywne (stawki ustawiane niezależnie od prądu).", "Water & wastewater billing active."), "ehx-badge");
      if (utils.has("gas")) add(body, "p", t("Rozliczanie gazu wymaga współczynnika kWh/m³ z rachunku dostawcy.", "Gas billing requires the kWh/m³ factor from your supplier bill."), "ehx-badge");
    } else if (step === 5) {
      const g = add(body, "div", "", "feature-grid");
      const presetSel = add(add(g, "label", t("Strategia budynku", "Building goal preset")), "select");
      for (const [val, lbl] of [
        ["automatic_adaptive", t("Automatyczny / adaptacyjny", "Automatic / adaptive")],
        ["balanced", t("Zrównoważony", "Balanced")],
        ["economy", t("Minimalny koszt całkowity", "Economy (lowest cost)")],
        ["comfort", t("Maksymalny komfort", "Comfort")],
        ["equipment_protection", t("Ochrona żywotności urządzeń", "Equipment protection")],
        ["energy_independence", t("Niezależność energetyczna", "Energy independence")],
        ["environmental", t("Środowiskowy", "Environmental")],
      ]) presetSel.add(new Option(lbl, val));
      presetSel.value = objectives.preset || "automatic_adaptive";
      presetSel.onchange = () => { objectives = { ...objectives, preset: presetSel.value }; };
      const minT = add(add(g, "label", t("Min. temperatura (°C)", "Min indoor temp (°C)")), "input");
      minT.type = "number"; minT.step = "0.5"; minT.value = objectives.hard_constraints?.min_indoor_temp_c ?? 19;
      minT.oninput = () => { objectives.hard_constraints = { ...objectives.hard_constraints, min_indoor_temp_c: Number(minT.value) }; };
      const maxT = add(add(g, "label", t("Max. temperatura (°C)", "Max indoor temp (°C)")), "input");
      maxT.type = "number"; maxT.step = "0.5"; maxT.value = objectives.hard_constraints?.max_indoor_temp_c ?? 24;
      maxT.oninput = () => { objectives.hard_constraints = { ...objectives.hard_constraints, max_indoor_temp_c: Number(maxT.value) }; };
    } else {
      // Stage 7: Independent per-module readiness + reference contamination check.
      const contam = dashData?.contamination;
      if (contam?.contaminated) {
        const warn = add(body, "div", "", "feedback error");
        add(warn, "p", lang === "pl" ? contam.consequences_pl : contam.consequences_en);
        const fixBtn = add(warn, "button", t("Napraw bezinwazyjnie", "Repair non-destructively"), "primary");
        fixBtn.type = "button";
        fixBtn.onclick = async () => {
          const res = await call("building/repair_apply");
          if (signal?.aborted) return;
          if (res?.model) model.devices = res.model.devices;
          dashData = await call("building/dashboard").catch(() => dashData);
          statusMessage = t(`Wykluczono ${res.quarantined_count ?? 0} wpisów referencyjnych.`, `Quarantined ${res.quarantined_count ?? 0} reference entries.`);
          draw();
        };
      }
      const readiness = dashData?.readiness;
      const mods = readiness?.modules || {};
      add(body, "strong", t(
        `Status ogólny: ${labelReadiness(readiness?.overall_status || "setup_required", lang)} · Potwierdzone urządzenia: ${model.devices.filter((d) => d.confirmed).length}`,
        `Overall: ${labelReadiness(readiness?.overall_status || "setup_required", lang)} · Confirmed devices: ${model.devices.filter((d) => d.confirmed).length}`,
      ));
      const rGrid = add(body, "div", "", "ehx-readiness-grid");
      for (const [capId, info] of Object.entries(mods)) {
        const tag = typeof navigate === "function" && info.target_view ? "button" : "div";
        const pill = add(rGrid, tag, "", "ehx-module-pill");
        if (tag === "button") {
          pill.type = "button";
          pill.style.textAlign = "left";
          pill.onclick = () => navigate(info.target_view);
        }
        pill.dataset.status = info.status;
        add(pill, "strong", labelCapability(capId, lang));
        add(pill, "span", labelReadiness(info.status, lang), "muted");
        if (Array.isArray(info.missing_items) && info.missing_items.length) {
          add(pill, "small", info.missing_items.map((m) => labelMissingItem(m, lang)).join(" · "), "muted");
        }
      }
      const finish = add(body, "button", t("Zakończ i zapisz konfigurację", "Finish & save configuration"), "primary");
      finish.type = "button";
      finish.onclick = () => save(true);
    }

    const nav = add(card, "div", "", "wizard-nav");
    const prev = add(nav, "button", t("Wstecz", "Back"));
    prev.type = "button"; prev.disabled = step === 0;
    prev.onclick = () => { step = Math.max(0, step - 1); draw(); };
    const saveBtn = add(nav, "button", t("Zapisz postęp", "Save draft"));
    saveBtn.type = "button"; saveBtn.onclick = () => save(false);
    const next = add(nav, "button", t("Dalej", "Next"), "primary");
    next.type = "button"; next.disabled = step === 6;
    next.onclick = () => { step = Math.min(6, step + 1); draw(); };
  }

  draw();
}
