// Typed, read-only measurement graph. HA validates every edit and compiles again on save.
export async function mount({ root, call, signal, lang, zone }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const title = {
    power: t("Moc", "Power"), percent: t("Poziom", "Level"), sum: t("Suma", "Sum"),
    difference: t("Różnica A − B", "Difference A − B"), scale: t("Mnożnik", "Scale"),
    power_limit: t("Próg mocy", "Power threshold"), percent_limit: t("Próg poziomu", "Level threshold"),
  };
  const messages = {
    schema: t("Nieprawidłowa struktura dokumentu.", "Invalid document structure."),
    version: t("Nieobsługiwana wersja.", "Unsupported version."),
    source: t("Wybierz dostępny czujnik zgodnej jednostki.", "Choose an available sensor in a compatible unit."),
    number: t("Sprawdź zakres liczby i dokładność do sześciu miejsc.", "Check the range and use up to six decimal places."),
    port: t("Połączenie prowadzi do brakującego portu.", "The connection references a missing port."),
    missing: t("Połącz wymagane wejście.", "Connect the required input."),
    dimension: t("Nie można łączyć mocy i procentów.", "Power and percentage ports cannot connect."),
    occupied: t("Wejście może mieć jedno źródło.", "An input accepts one source."),
    cycle: t("Usuń połączenie tworzące pętlę.", "Remove the connection creating a loop."),
    complexity: t("Przekroczono limit grafu.", "The graph exceeds the supported size."),
    duplicate: t("Identyfikatory bloków muszą być różne.", "Blocks require unique IDs."),
    unknown: t("Nieobsługiwany typ bloku.", "Unsupported block type."),
    label: t("Podaj nazwę do 64 znaków.", "Enter a name of up to 64 characters."),
    position: t("Pozycja poza obszarem roboczym.", "Position outside the workspace."),
    stale_configuration: t("Inny administrator zmienił graf. Odśwież widok.", "The saved graph changed. Refresh the view."),
    invalid_configuration: t("Sprawdź graf i dostępność czujników.", "Check the graph and sensor availability."),
  };
  const data = await call("blocks/dashboard");
  if (signal.aborted) return;
  const kinds = new Map(data.types.map(item => [item.type, item]));
  const compatible = kind => data.sources.filter(s => kind.unit === "%" ? s.unit === "%" : ["W", "kW"].includes(s.unit));
  const available = kind => kind.parameter !== "entity_id" || compatible(kind).length > 0;
  const snapshot = value => JSON.stringify(value);
  let graph = data.graph, revision = data.configuration_revision, generation = data.generation;
  let saved = snapshot(graph), readings = data.readings, selected = graph.blocks[0]?.id;
  let zoom = 1, sequence = 0, pending, clipboard, saving = false;
  const undo = [], redo = [];
  const byId = id => graph.blocks.find(block => block.id === id);
  const display = block => block.label + " · " + block.id;
  const numeric = new Intl.NumberFormat(lang, { maximumFractionDigits: 4 });
  const clock = new Intl.DateTimeFormat(lang, { timeZone: zone, hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const add = (parent, tag, text = "", cls = "") => {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    parent.append(node);
    return node;
  };
  const button = (parent, text, onclick, id = "") => {
    const node = Object.assign(add(parent, "button", text), { type: "button", onclick });
    if (id) node.id = "blocks-" + id;
    return node;
  };
  const select = (parent, text) => add(add(parent, "label", text), "select");
  root.replaceChildren();
  add(root, "style", `
    .bs-tools { display:flex; flex-wrap:wrap; align-items:end; gap:8px; min-width:0 }
    .bs-tools label { flex:1 1 158px; min-width:0 }
    #blocks-board { max-width:100%; min-width:0; height:clamp(265px,40vh,470px); overflow:auto;
      border:1px solid var(--ehx-border); border-radius:12px; cursor:grab; overscroll-behavior:contain;
      background:radial-gradient(var(--ehx-border) 1px, transparent 1px) 0 0/18px 18px var(--ehx-page-background) }
    .bs-plane { position:relative; transform-origin:0 0 }
    .bs-fitted { overflow:hidden; position:relative }
    .bs-plane svg { position:absolute; inset:0; pointer-events:none; stroke:var(--ehx-accent-primary);
      stroke-width:2; fill:none }
    .bs-node { position:absolute; width:180px; height:94px; display:grid; gap:4px; padding:10px;
      text-align:left; cursor:move; touch-action:none; user-select:none; align-content:center }
    .bs-node > span { display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
    .bs-node[aria-pressed=true] { border:2px solid var(--ehx-accent-primary); box-shadow:0 0 0 2px var(--ehx-navigation-background) }
    .bs-node small { color:var(--ehx-text-secondary) }
    .bs-node[data-alert=true] small { color:var(--ehx-critical-text) }
    .bs-node[data-problem=true] { border-color:var(--ehx-critical-text) }
    .bs-panel fieldset { border:0; padding:0; margin:0; min-width:0; display:grid; gap:12px }
    .bs-panel select, .bs-panel input { max-width:100%; min-width:0 }
    .bs-panel details > summary { cursor:pointer; padding:8px 0 }
    #blocks-status[data-error=true] { color:var(--ehx-critical-text) }
  `);
  const panel = add(root, "section", "", "card compact bs-panel");
  add(panel, "h2", t("Graf pomiarów", "Measurement graph"));
  add(panel, "p", t("Połącz sygnały, aby sprawdzić obliczenia. Ten graf opisuje zależności między pomiarami. Nie zmienia okablowania ani nie steruje urządzeniami.",
    "Connect signals to inspect calculations. This graph describes measurement relationships. It cannot change wiring or operate devices."), "muted");
  const editor = add(panel, "fieldset");
  const tools = add(editor, "div", "", "bs-tools");
  const palette = select(tools, t("Typ bloku", "Block type"));
  palette.id = "blocks-kind";
  for (const kind of kinds.values()) {
    const option = new Option(title[kind.type] + " · " + kind.unit + (available(kind) ? "" : t(" · brak źródeł", " · no sources")), kind.type);
    option.disabled = !available(kind);
    palette.add(option);
  }
  palette.value = data.types.find(available)?.type || "";
  const insert = button(tools, t("Dodaj blok", "Add block"), () => change(() => {
    const block = make(palette.value, graph.blocks.length);
    graph.blocks.push(block);
    selected = block.id;
  }), "add");
  const back = button(tools, t("Cofnij", "Undo"), () => restore(undo, redo), "undo");
  const forward = button(tools, t("Ponów", "Redo"), () => restore(redo, undo), "redo");
  const save = button(tools, t("Zapisz graf", "Save graph"), () => check(true), "save");
  save.className = "primary";
  const status = add(editor, "p", "", "muted");
  status.id = "blocks-status";
  status.setAttribute("role", "status");
  const canvas = add(editor, "div");
  canvas.id = "blocks-board";
  canvas.tabIndex = 0;
  const fit = add(canvas, "div", "", "bs-fitted");
  const plane = add(fit, "div", "", "bs-plane");
  const view = add(editor, "div", "", "bs-tools");
  button(view, "−", () => rescale(-0.15)).ariaLabel = t("Pomniejsz", "Zoom out");
  const ratio = button(view, "100%", () => rescale(1 - zoom));
  button(view, "+", () => rescale(0.15)).ariaLabel = t("Powiększ", "Zoom in");
  const pick = select(view, t("Wybrany blok", "Selected block"));
  pick.onchange = () => { selected = pick.value; draw(false); };
  const inspector = add(editor, "div", "", "body");
  const wires = add(editor, "details");
  const files = add(editor, "details");
  add(files, "summary", t("Szablony, import i eksport", "Templates, import and export"));
  const actions = add(files, "div", "", "bs-tools");
  button(actions, t("Produkcja − pobór", "Generation − load"), () => template("power"));
  button(actions, t("Próg poziomu", "Level threshold"), () => template("percent"));
  button(actions, t("Eksport JSON", "Export JSON"), () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(graph, null, 2)], { type: "application/json" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: "effihavex-graph-v1.json" });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  const file = add(add(actions, "label", t("Importuj do szkicu", "Import draft")), "input");
  file.type = "file";
  file.accept = ".json,application/json";
  file.onchange = async () => {
    const item = file.files[0];
    file.value = "";
    if (!item) return;
    const before = sequence;
    try {
      if (item.size > 65536) throw new Error();
      const imported = JSON.parse(await item.text());
      const reply = await call("blocks/validate", { configuration_revision: revision, graph: imported });
      if (before !== sequence || signal.aborted || saving) return;
      if (!reply.graph) { show(reply.issue); return; }
      change(() => { graph = reply.graph; selected = graph.blocks[0]?.id; });
    } catch (e) { if (before === sequence) show({ code: e.code || "schema" }); }
  };
  add(files, "p", t("Plik zawiera przypisania encji. Import lub wybór szablonu zastępuje szkic. Przed zapisem sprawdź źródła.",
    "Files include entity mappings. Import or template selection replaces the draft. Check the sources before saving."), "muted");

  function show(issue, note = "") {
    status.dataset.error = String(Boolean(issue));
    for (const card of plane.querySelectorAll(".bs-node")) card.dataset.problem = String(card.dataset.id === issue?.block);
    const message = messages[issue?.code] || t("Dane niedostępne. Odśwież widok.", "Unavailable. Refresh this view.");
    status.textContent = issue ? [issue.block, issue.port, message].filter(Boolean).join(" · ") : note;
    save.disabled = Boolean(issue) || snapshot(graph) === saved;
  }

  async function check(apply) {
    const token = ++sequence;
    clearTimeout(pending);
    save.disabled = true;
    if (apply) { saving = true; editor.disabled = true; }
    try {
      const reply = await call("blocks/" + (apply ? "save" : "validate"), { configuration_revision: revision, graph });
      if (signal.aborted || token !== sequence) return;
      if (apply && !reply.issue) {
        saved = snapshot(graph);
        readings = reply.readings;
        revision = reply.configuration_revision;
        generation = reply.generation;
        draw(false);
      }
      show(reply.issue, summary(reply.order));
    } catch (e) { if (token === sequence) show({ code: e.code }); }
    finally { if (apply) { saving = false; editor.disabled = false; } }
  }
  function summary(order) {
    const state = snapshot(graph) === saved ? t("Zapisana wersja ", "Saved revision ") + generation
      : t("Poprawny szkic", "Valid draft");
    return order.length ? state + " · " + order.join(" → ") : t("Dodaj blok lub wybierz szablon poniżej.", "Add a block or choose a template below.");
  }
  function changed() {
    sequence++;
    draw(true);
    status.textContent = t("Sprawdzanie…", "Checking…");
    save.disabled = true;
    clearTimeout(pending);
    pending = setTimeout(() => check(false), 220);
  }
  signal.addEventListener("abort", () => clearTimeout(pending), { once: true });
  function change(action) {
    if (saving || signal.aborted) return;
    const before = snapshot(graph);
    action();
    if (before === snapshot(graph)) return;
    undo.push(before);
    if (undo.length > 32) undo.shift();
    redo.length = 0;
    changed();
  }
  function restore(from, to) {
    if (!from.length) return;
    to.push(snapshot(graph));
    graph = JSON.parse(from.pop());
    changed();
  }
  function make(type, index) {
    let counter = 1;
    while (byId("b" + counter)) counter++;
    const param = kinds.get(type).parameter;
    const parameters = param ? { [param]: param === "entity_id" ? "" : "1" } : {};
    return { type, id: "b" + counter, version: 1, label: title[type], parameters,
      x: 16 + index % 4 * 212, y: 16 + Math.floor(index / 4) * 112 };
  }
  function wire(source, target, input) { return { source, output: "value", target, input }; }
  function template(type) {
    change(() => {
      graph = { schema_version: 1, blocks: [], connections: [] };
      for (const name of (type === "power" ? ["power", "power", "difference", "power_limit"] : ["percent", "percent_limit"])) {
        graph.blocks.push(make(name, graph.blocks.length));
      }
      if (type === "power") {
        const [pv, load] = graph.blocks;
        pv.label = t("Produkcja PV", "PV generation");
        load.label = t("Pobór", "Demand");
        load.x = 16; load.y = 144;
        graph.blocks[2].x = 250; graph.blocks[2].y = 80;
        graph.blocks[3].x = 490; graph.blocks[3].y = 80;
        graph.connections.push(wire("b1", "b3", "a"), wire("b2", "b3", "b"), wire("b3", "b4", "x"));
      } else {
        graph.blocks[1].parameters.limit = "80";
        graph.connections.push(wire("b1", "b2", "x"));
      }
      selected = "b1";
    });
  }
  function paste(block) {
    if (!block || graph.blocks.length >= data.max_blocks) return;
    change(() => {
      const next = make(block.type, graph.blocks.length);
      next.label = block.label;
      next.parameters = { ...block.parameters };
      graph.blocks.push(next);
      selected = next.id;
    });
  }
  function properties(block) {
    inspector.replaceChildren();
    if (!block) return;
    const kind = kinds.get(block.type);
    add(inspector, "h3", title[block.type] + " · " + block.id);
    const fields = add(inspector, "div", "", "feature-grid");
    const name = add(add(fields, "label", t("Nazwa", "Name")), "input");
    name.value = block.label;
    name.maxLength = 64;
    name.onchange = () => change(() => block.label = name.value.trim() || title[block.type]);
    const param = kind.parameter;
    if (param === "entity_id") {
      const sensor = select(fields, t("Czujnik", "Sensor"));
      sensor.id = "blocks-source";
      sensor.add(new Option(t("Wybierz czujnik", "Choose sensor"), ""));
      for (const option of compatible(kind)) sensor.add(new Option(option.name + " · " + option.entity_id + " · " + option.unit, option.entity_id));
      const current = block.parameters.entity_id;
      if (current && !compatible(kind).some(s => s.entity_id === current)) sensor.add(new Option(t("Brak · ", "Missing · ") + current, current));
      sensor.value = current;
      sensor.onchange = () => change(() => block.parameters.entity_id = sensor.value);
    } else if (param) {
      const label = param === "factor" ? title.scale : t("Próg", "Threshold") + " · " + kind.unit;
      const value = add(add(fields, "label", label), "input");
      value.inputMode = "decimal";
      value.maxLength = 14;
      value.value = block.parameters[param];
      value.onchange = () => change(() => block.parameters[param] = value.value.trim().replace(",", "."));
    }
    for (const port of kind.inputs) {
      const field = select(fields, t("Wejście ", "Input ") + port.toUpperCase() + " · " + kind.unit);
      field.add(new Option(t("Bez połączenia", "Not connected"), ""));
      for (const other of graph.blocks) {
        const def = kinds.get(other.type);
        if (other !== block && def.output && def.unit === kind.unit) field.add(new Option(display(other), other.id));
      }
      const matches = edge => edge.target === block.id && edge.input === port;
      field.value = graph.connections.find(matches)?.source ?? "";
      field.onchange = () => change(() => {
        graph.connections = graph.connections.filter(edge => !matches(edge));
        if (field.value) graph.connections.push(wire(field.value, block.id, port));
      });
    }
    const actions = add(inspector, "div", "", "bs-tools");
    button(actions, t("Duplikuj", "Duplicate"), () => paste(block)).disabled = insert.disabled;
    button(actions, t("Kopiuj ustawienia", "Copy settings"), () => {
      clipboard = { type: block.type, label: block.label, parameters: { ...block.parameters } };
      properties(block);
    });
    button(actions, t("Wklej jako nowy", "Paste as new"), () => paste(clipboard)).disabled = !clipboard || insert.disabled;
    button(actions, t("Usuń blok", "Remove block"), () => change(() => {
      graph.blocks = graph.blocks.filter(b => b !== block);
      graph.connections = graph.connections.filter(e => e.target !== block.id && e.source !== block.id);
    })).className = "critical";
    const sample = snapshot(graph) === saved && readings[block.id];
    if (sample?.reported_at) add(inspector, "p", t("Najstarszy pomiar · ", "Oldest reading · ") +
      clock.format(new Date(sample.reported_at)) + " · " + zone, "muted");
  }
  function rescale(delta) {
    zoom = Math.min(1.75, Math.max(0.4, zoom + delta));
    ratio.textContent = Math.round(100 * zoom) + "%";
    const width = Math.max(760, ...graph.blocks.map(b => b.x + 300));
    const height = Math.max(520, ...graph.blocks.map(b => b.y + 200));
    Object.assign(plane.style, { width: width + "px", height: height + "px", transform: "scale(" + zoom + ")" });
    Object.assign(fit.style, { width: width * zoom + "px", height: height * zoom + "px" });
  }
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("width", "100%"); svg.setAttribute("height", "100%");
  function drawWires(moving, x, y) {
    svg.replaceChildren();
    for (const edge of graph.connections) {
      const a = byId(edge.source), b = byId(edge.target);
      if (!a || !b) continue;
      const ax = (a === moving ? x : a.x) + 180, ay = (a === moving ? y : a.y) + 47;
      const bx = b === moving ? x : b.x, by = (b === moving ? y : b.y) + (edge.input === "b" ? 65 : 35);
      const path = document.createElementNS(svg.namespaceURI, "path");
      path.setAttribute("d", "M" + ax + "," + ay + " C" + (ax + 48) + "," + ay + " " + (bx - 48) + "," + by + " " + bx + "," + by);
      svg.append(path);
    }
  }
  function draggable(card, block) {
    card.onpointerdown = event => {
      if (!event.isPrimary || event.button !== 0 || saving) return;
      card.setPointerCapture(event.pointerId);
      let x = block.x, y = block.y;
      const clamp = n => Math.min(4000, Math.max(0, Math.round(n)));
      card.onpointermove = move => {
        x = clamp(block.x + (move.clientX - event.clientX) / zoom);
        y = clamp(block.y + (move.clientY - event.clientY) / zoom);
        card.style.left = x + "px"; card.style.top = y + "px";
        drawWires(block, x, y);
      };
      card.onlostpointercapture = () => {
        card.onpointermove = null;
        if (x !== block.x || y !== block.y) change(() => {
          block.x = x; block.y = y;
          selected = block.id;
        });
      };
    };
  }
  canvas.onpointerdown = event => {
    if (event.target.closest("button") || event.pointerType !== "mouse" || event.button !== 0) return;
    const { scrollLeft, scrollTop } = canvas;
    canvas.setPointerCapture(event.pointerId);
    canvas.onpointermove = move => canvas.scrollTo(scrollLeft + event.clientX - move.clientX, scrollTop + event.clientY - move.clientY);
    canvas.onlostpointercapture = () => { canvas.onpointermove = null; };
  };
  function draw(focus) {
    if (!byId(selected)) selected = graph.blocks[0]?.id;
    pick.replaceChildren(...graph.blocks.map(b => new Option(display(b), b.id)));
    pick.value = selected ?? "";
    back.disabled = !undo.length;
    forward.disabled = !redo.length;
    insert.disabled = graph.blocks.length >= data.max_blocks;
    plane.replaceChildren(svg);
    rescale(0);
    drawWires();
    const clean = snapshot(graph) === saved;
    for (const block of graph.blocks) {
      const card = button(plane, "", () => { selected = block.id; draw(false); });
      card.className = "bs-node";
      card.dataset.id = block.id;
      card.setAttribute("aria-pressed", String(block.id === selected));
      card.style.left = block.x + "px"; card.style.top = block.y + "px";
      add(card, "span", display(block));
      add(card, "span", title[block.type]);
      const sample = clean && readings[block.id];
      card.dataset.alert = String(Boolean(sample?.above_limit));
      add(card, "small", sample?.value != null ? numeric.format(Number(sample.value)) + " " + sample.unit +
        (sample.above_limit ? t(" · powyżej progu", " · above limit") : "") :
        clean ? t("Brak świeżych danych", "No fresh data") : t("Szkic", "Draft") + " · " + kinds.get(block.type).unit);
      draggable(card, block);
      if (focus && block.id === selected) {
        if (block.x * zoom < canvas.scrollLeft || (block.x + 180) * zoom > canvas.scrollLeft + canvas.clientWidth)
          canvas.scrollLeft = Math.max(0, block.x * zoom - 16);
        if (block.y * zoom < canvas.scrollTop || (block.y + 94) * zoom > canvas.scrollTop + canvas.clientHeight)
          canvas.scrollTop = Math.max(0, block.y * zoom - 16);
      }
    }
    if (!graph.blocks.length) add(plane, "p", t("Dodaj blok pomiarowy. Połączenia ustawisz pod grafem.",
      "Add a meter block. Configure connections below the graph."), "card");
    properties(byId(selected));
    wires.replaceChildren();
    add(wires, "summary", t("Połączenia", "Connections") + " · " + graph.connections.length);
    for (const edge of graph.connections) {
      const row = add(wires, "div", "", "bs-tools");
      add(row, "p", edge.source + " → " + edge.target + " · " + edge.input.toUpperCase());
      button(row, t("Odłącz", "Disconnect"), () => change(() => graph.connections = graph.connections.filter(e => e !== edge)));
    }
  }
  draw(false);
  show(data.issue, summary(data.order));
}
