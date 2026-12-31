// Interactive Semantic Building Relationship Explorer, Device Manager & Room Comfort Editor (WP11).
import { relationshipCanvas } from "./charts.js";
import { labelCategory, labelEvidence, labelRelation } from "./i18n.js";

export async function mount({ root, call, signal, lang, view }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let graph = null;
  let state = null;
  try {
    [graph, state] = await Promise.all([
      call("building/relationships"),
      call("building/get_model"),
    ]);
  } catch {
    root.textContent = t("Nie udało się wczytać modelu budynku.", "Could not load building model.");
    return;
  }
  if (signal?.aborted) return;

  let selectedId = graph?.nodes?.[0]?.id || null;
  let selectedEdge = null;
  let detail = null;
  let notice = "";
  let perspective = "all";
  let search = "";
  let zoom = 1;
  const showGraph = relationshipCanvas(signal);
  const model = state?.model ? JSON.parse(JSON.stringify(state.model)) : { profile: {}, rooms: [], devices: [], relationships: [] };

  const PERSPECTIVES = {
    all: { pl: "Cały budynek", en: "All", media: null },
    electricity: { pl: "Prąd i PV", en: "Electricity & PV", media: new Set(["electricity"]) },
    thermal: { pl: "Ciepło i HVAC", en: "Thermal & HVAC", media: new Set(["heat", "gas"]) },
    comfort: { pl: "Komfort i powietrze", en: "Comfort & air", media: new Set(["comfort", "air"]) },
    water: { pl: "Woda", en: "Water", media: new Set(["water"]) },
    dependencies: { pl: "Zależności", en: "Dependencies", media: new Set(["data", "control", "economic"]) },
  };

  async function selectNode(node) {
    selectedId = node.id;
    selectedEdge = null;
    detail = null;
    if (node.kind !== "building" && node.kind !== "room") {
      let response = null;
      try { response = await call("building/device_detail", { device_id: node.id }); } catch { /* Keep basic data. */ }
      if (selectedId !== node.id || signal?.aborted) return;
      detail = response;
    }
    if (!signal?.aborted) draw();
  }

  async function saveModel() {
    notice = t("Zapisywanie…", "Saving…");
    draw();
    try {
      const res = await call("building/save_model", { model });
      if (res?.model) Object.assign(model, res.model);
      graph = await call("building/relationships");
      notice = t("Zapisano model budynku.", "Saved building model.");
    } catch {
      notice = t("Błąd zapisu modelu budynku.", "Failed to save building model.");
    }
    if (!signal?.aborted) draw();
  }

  function filteredGraph() {
    const allNodes = graph?.nodes || [];
    const allEdges = graph?.edges || [];
    const pMedia = PERSPECTIVES[perspective]?.media || null;
    const edges = pMedia ? allEdges.filter((e) => pMedia.has(e.medium)) : allEdges;
    let nodes = allNodes;
    if (pMedia) {
      const keep = new Set(edges.flatMap((e) => [e.source_id, e.target_id]));
      const rootNode = allNodes.find((n) => n.kind === "building");
      if (rootNode) keep.add(rootNode.id);
      nodes = allNodes.filter((n) => keep.has(n.id));
    }
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const matched = new Set(nodes.filter((n) => `${n.label} ${n.kind} ${n.id}`.toLowerCase().includes(q)).map((n) => n.id));
      const nearby = new Set(matched);
      for (const edge of edges) {
        if (matched.has(edge.source_id)) nearby.add(edge.target_id);
        if (matched.has(edge.target_id)) nearby.add(edge.source_id);
      }
      nodes = nodes.filter((n) => nearby.has(n.id));
    }
    return { nodes, edges };
  }

  function draw(reset = false) {
    root.replaceChildren();
    const headCard = add(root, "section", "", "card compact");
    add(headCard, "h2", view === "digital-twin"
      ? t("Cyfrowy bliźniak i eksplorator relacji", "Digital twin & relationship explorer")
      : t("Urządzenia, instalacje i komfort", "Devices, installations & comfort"));
    if (notice) add(headCard, "p", notice, "feedback");

    // Perspective tabs, search & zoom/pan toolbar.
    const tabs = add(headCard, "div", "", "ehx-chip-row");
    for (const [key, cfg] of Object.entries(PERSPECTIVES)) {
      const b = add(tabs, "button", lang === "pl" ? cfg.pl : cfg.en, perspective === key ? "primary" : "");
      b.type = "button"; b.onclick = () => { perspective = key; selectedEdge = null; draw(true); };
    }
    const toolbar = add(headCard, "div", "", "ehx-rel-toolbar");
    const qIn = add(toolbar, "input");
    qIn.type = "search"; qIn.placeholder = t("Szukaj węzła…", "Search node…"); qIn.value = search;
    qIn.setAttribute("aria-label", qIn.placeholder);
    qIn.oninput = () => {
      search = qIn.value;
      selectedEdge = null;
      const { selectionStart, selectionEnd } = qIn;
      draw(true);
      const field = root.querySelector(".ehx-rel-toolbar input");
      field.focus({ preventScroll: true });
      field.setSelectionRange(selectionStart, selectionEnd);
    };
    for (const [lbl, fn] of [
      ["+", () => { zoom = Math.min(2.5, zoom + 0.2); draw(); }],
      ["−", () => { zoom = Math.max(0.6, zoom - 0.2); draw(); }],
      ["←", () => canvas.scrollBy({ left: -140, behavior: "smooth" })],
      ["→", () => canvas.scrollBy({ left: 140, behavior: "smooth" })],
      [t("Dopasuj", "Fit"), () => { zoom = 1; draw(true); }],
    ]) {
      const b = add(toolbar, "button", lbl);
      b.type = "button"; b.onclick = fn;
    }

    const { nodes, edges } = filteredGraph();
    const canvas = add(headCard, "div", "", "ehx-rel-canvas");
    showGraph(canvas, {
      nodes, edges, selectedId, selectedEdgeId: selectedEdge?.rel_id || null,
      onSelect: selectNode, onSelectEdge: (edge) => { selectedEdge = edge; selectedId = null; draw(); },
      zoom, reset, lang,
    });
    add(headCard, "p", t(
      "Linia ciągła = potwierdzone fizycznie · przerywana = zaobserwowane · kropkowana = wywnioskowane/szacowane.",
      "Solid line = physically configured · dashed = observed · dotted = inferred/estimated.",
    ), "muted");

    const name = id => nodes.find(n => n.id === id)?.label || id;
    if (selectedEdge && edges.some(e => e.rel_id === selectedEdge.rel_id)
        && [selectedEdge.source_id, selectedEdge.target_id].every(id => nodes.some(n => n.id === id))) {
      const box = add(headCard, "div", "", "ehx-kpi-card");
      add(box, "strong", `${name(selectedEdge.source_id)} → ${labelRelation(selectedEdge.relation, lang)} → ${name(selectedEdge.target_id)}`);
      add(box, "span", `${labelEvidence(selectedEdge.evidence, lang)}${selectedEdge.confidence != null ? ` · ${(selectedEdge.confidence * 100).toFixed(0)}%` : ""}`, "muted");
      if (selectedEdge.reason || selectedEdge.note) add(box, "small", selectedEdge.reason || selectedEdge.note, "muted");
    } else if (selectedId && nodes.some(n => n.id === selectedId)) {
      const node = (graph?.nodes || []).find((n) => n.id === selectedId);
      const box = add(headCard, "div", "", "ehx-kpi-card");
      add(box, "strong", node ? `${node.label} · ${labelCategory(node.kind, lang)}` : selectedId);
      const linked = (graph?.edges || []).filter((e) => e.source_id === selectedId || e.target_id === selectedId);
      add(box, "span", t(`Połączeń: ${linked.length}`, `Links: ${linked.length}`), "muted");
      if (detail?.measurements) {
        const ul = add(box, "ul", "", "issue-list");
        for (const [role, m] of Object.entries(detail.measurements)) {
          add(ul, "li", `${role}: ${m.entity_id} = ${m.value ?? "—"} ${m.unit || ""}`);
        }
      }
    }

    // Room comfort editor.
    const roomCard = add(root, "section", "", "card compact");
    add(roomCard, "h3", t("Pomieszczenia i progi komfortu", "Rooms & comfort limits"));
    if (!model.rooms?.length) {
      add(roomCard, "p", t("Brak pomieszczeń. Zaimportuj je z Home Assistant w Kreatorze.", "No rooms yet. Import them from Home Assistant in the Setup Wizard."), "muted");
    } else {
      const grid = add(roomCard, "div", "", "ehx-grid-cards");
      for (const r of model.rooms) {
        const c = add(grid, "div", "", "ehx-kpi-card");
        add(c, "strong", r.name);
        const minIn = add(add(c, "label", t("Min °C", "Min °C")), "input");
        minIn.type = "number"; minIn.step = "0.5"; minIn.value = r.min_temp_c ?? 19;
        minIn.onchange = () => { r.min_temp_c = Number(minIn.value); };
        const maxIn = add(add(c, "label", t("Max °C", "Max °C")), "input");
        maxIn.type = "number"; maxIn.step = "0.5"; maxIn.value = r.max_temp_c ?? 24;
        maxIn.onchange = () => { r.max_temp_c = Number(maxIn.value); };
      }
      const saveBtn = add(roomCard, "button", t("Zapisz progi komfortu", "Save comfort limits"), "primary");
      saveBtn.type = "button"; saveBtn.onclick = saveModel;
    }

    // Interactive Relationship Editor (backed directly by canonical UniversalBuildingModel).
    const relEdit = add(root, "section", "", "card compact");
    add(relEdit, "h3", t("Edytor relacji budynku", "Building relationship editor"));
    const relForm = add(relEdit, "form", "", "feature-grid");
    const nodeChoices = [
      { id: model.profile?.building_id || "home", label: model.profile?.name || t("Budynek", "Building") },
      ...(model.rooms || []).map((r) => ({ id: r.room_id, label: r.name })),
      ...(model.devices || []).map((d) => ({ id: d.device_id, label: d.name })),
    ];
    const srcSel = add(add(relForm, "label", t("Źródło", "Source")), "select");
    const dstSel = add(add(relForm, "label", t("Cel", "Target")), "select");
    for (const nc of nodeChoices) {
      srcSel.add(new Option(nc.label, nc.id));
      dstSel.add(new Option(nc.label, nc.id));
    }
    if (nodeChoices.length > 1) dstSel.selectedIndex = 1;
    const relTypeSel = add(add(relForm, "label", t("Relacja", "Relation")), "select");
    for (const rType of [
      "supplies_electricity", "consumes_electricity", "supplies_heat", "transfers_heat",
      "supplies_water", "measures", "located_in", "affects_comfort", "depends_on",
      "stores_energy_for", "exchanges_air_with",
    ]) relTypeSel.add(new Option(labelRelation(rType, lang), rType));
    const medSel = add(add(relForm, "label", t("Medium", "Medium")), "select");
    for (const m of ["electricity", "heat", "water", "gas", "air", "comfort", "data"]) medSel.add(new Option(m, m));
    const addRelBtn = add(relForm, "button", t("Dodaj relację", "Add link"), "primary");
    addRelBtn.type = "submit";
    relForm.onsubmit = async (ev) => {
      ev.preventDefault();
      if (srcSel.value === dstSel.value) {
        notice = t("Nie można utworzyć relacji do samego siebie.", "Self-loop relationships are not allowed.");
        draw(); return;
      }
      model.relationships = model.relationships || [];
      model.relationships.push({
        rel_id: `rel_${Date.now()}`,
        source_id: srcSel.value,
        target_id: dstSel.value,
        relation: relTypeSel.value,
        medium: medSel.value,
        evidence: "physical_configured",
        confirmed: true,
        reason: t("Dodane ręcznie w Centrum instalacji.", "Added manually in Installation Management Centre."),
      });
      await saveModel();
    };
    if (selectedEdge) {
      const delRel = add(relEdit, "button", t("Usuń zaznaczoną relację", "Remove selected link"));
      delRel.type = "button";
      delRel.onclick = async () => {
        model.relationships = (model.relationships || []).filter((r) => r.rel_id !== selectedEdge.rel_id);
        selectedEdge = null;
        await saveModel();
      };
    }

    // Installation Management Centre: inventory + add/confirm/remove.
    const devCard = add(root, "section", "", "card compact");
    add(devCard, "h3", t("Centrum zarządzania instalacjami i urządzeniami", "Installation & device management centre"));
    const addDevForm = add(devCard, "form", "", "feature-grid");
    const newName = add(add(addDevForm, "label", t("Nazwa urządzenia", "Device name")), "input");
    newName.placeholder = t("np. Pompa ciepła", "e.g. Heat pump");
    const newCat = add(add(addDevForm, "label", t("Kategoria", "Category")), "select");
    for (const c of [
      "electricity_meter", "pv_inverter", "battery_storage", "heat_pump_hvac",
      "gas_boiler", "water_meter", "gas_meter", "ventilation",
      "comfort_room", "lighting_zone", "ev_charger", "flexible_appliance",
    ]) newCat.add(new Option(labelCategory(c, lang), c));
    const addDevBtn = add(addDevForm, "button", t("Dodaj instalację", "Add installation"), "primary");
    addDevBtn.type = "submit";
    addDevForm.onsubmit = async (ev) => {
      ev.preventDefault();
      const label = newName.value.trim();
      if (!label) return;
      model.devices = model.devices || [];
      model.devices.push({
        device_id: `${newCat.value.slice(0, 6)}_${Date.now()}`.slice(0, 32),
        name: label,
        category: newCat.value,
        enabled: true,
        confirmed: true,
        scope: "user_confirmed",
        room_id: model.rooms?.[0]?.room_id || null,
        capabilities: newCat.value === "flexible_appliance" ? ["measure", "flexible_load"] : ["measure"],
        entity_bindings: {},
        provenance: "user_configured",
        verification_status: "user_confirmed",
      });
      await saveModel();
    };
    const dGrid = add(devCard, "div", "", "ehx-grid-cards");
    for (const d of model.devices || []) {
      const c = add(dGrid, "article", "", "ehx-kpi-card");
      add(c, "strong", d.name);
      add(c, "span", `${labelCategory(d.category, lang)} · ${d.confirmed ? t("potwierdzone", "confirmed") : t("wykryte", "discovered")}`, "muted");
      const actions = add(c, "div", "", "ehx-chip-row");
      if (!d.confirmed) {
        const cf = add(actions, "button", t("Potwierdź", "Confirm"), "primary");
        cf.type = "button";
        cf.onclick = async () => { d.confirmed = true; d.scope = "user_confirmed"; d.verification_status = "user_confirmed"; await saveModel(); };
      }
      const rm = add(actions, "button", t("Usuń", "Remove"));
      rm.type = "button";
      rm.onclick = async () => {
        model.devices = (model.devices || []).filter((x) => x.device_id !== d.device_id);
        model.relationships = (model.relationships || []).filter((r) => r.source_id !== d.device_id && r.target_id !== d.device_id);
        await saveModel();
      };
    }
    if (!(model.devices || []).length) add(devCard, "p", t("Brak dodanych urządzeń. Użyj formularza powyżej lub Kreatora konfiguracji.", "No devices configured yet. Use the form above or the Setup Wizard."), "muted");
  }

  draw();
}
