// Lightweight zero-dependency inline SVG charts with theme-safe contrast & missing-data semantics.
const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

export function renderEnergyFlowSvg({
  pvKw = null,
  loadKw = null,
  gridImportKw = null,
  gridExportKw = null,
  batteryKw = null,
  socPct = null,
  pvState = "not_installed",
  batteryState = "not_installed",
  gridState = "valid_measurement",
  lang = "en",
}) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const fmtVal = (v, st) => {
    if (st === "not_configured") return t("Nie skonfig.", "Not configured");
    if (st === "unavailable" || st === "stale") return t("Brak danych", "Unavailable");
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
    return `${Number(v).toFixed(2)} kW`;
  };
  const showPv = pvState !== "not_installed";
  const showBattery = batteryState !== "not_installed";
  const imp = typeof gridImportKw === "number" && Number.isFinite(gridImportKw) ? gridImportKw : null;
  const exp = typeof gridExportKw === "number" && Number.isFinite(gridExportKw) ? gridExportKw : null;
  const knownGrid = gridState === "valid_measurement" && imp !== null && exp !== null && imp >= 0 && exp >= 0;
  const gridNetText = knownGrid ? fmtVal(imp - exp, gridState) : fmtVal(null, "unavailable");

  const svg = svgEl("svg", {
    viewBox: "0 0 420 184",
    role: "img",
    "aria-label": t("Schemat przepływu energii budynku", "Building energy flow diagram"),
    class: "ehx-flow-svg",
  });

  const box = (x, y, title, value, color, dashed = false) => {
    const g = svgEl("g");
    g.append(svgEl("rect", {
      x, y, width: 118, height: 50, rx: 10,
      fill: "var(--ehx-card-background)",
      stroke: color,
      "stroke-width": dashed ? 1.5 : 2,
      "stroke-dasharray": dashed ? "4 3" : "none",
    }));
    const titleNode = svgEl("text", {
      x: x + 59, y: y + 18, "text-anchor": "middle", "font-size": 10.5,
      fill: "var(--ehx-text-secondary)",
    });
    titleNode.textContent = title;
    const valNode = svgEl("text", {
      x: x + 59, y: y + 37, "text-anchor": "middle", "font-size": 12.5,
      "font-weight": 700, fill: "var(--ehx-text-primary)",
    });
    valNode.textContent = value;
    g.append(titleNode, valNode);
    return g;
  };

  const line = (x1, y1, x2, y2, active, color) =>
    svgEl("line", {
      x1, y1, x2, y2,
      stroke: active ? color : "var(--ehx-border)",
      "stroke-width": active ? 2.6 : 1.4,
      "stroke-dasharray": active ? "none" : "4 4",
    });

  // Grid <-> Home (always visible)
  const gridActive = knownGrid && Math.abs(imp - exp) > 0.01;
  const gridColor = knownGrid && exp > imp ? "var(--ehx-status-success)" : "var(--ehx-accent-primary)";
  svg.append(
    line(270, 92, 294, 48, gridActive, gridColor),
    box(292, 20, t("Sieć netto", "Net grid"), gridNetText, gridColor, !knownGrid),
    box(151, 67, t("Dom", "Home"), fmtVal(loadKw, loadKw === null ? "unavailable" : "valid_measurement"), "var(--ehx-accent-primary)", loadKw === null),
  );

  // PV only if installed or explicitly flagged not_configured (never 0.00 kW when unknown).
  if (showPv) {
    const pvMeasured = pvState === "valid_measurement" || pvState === "valid_measured_zero";
    svg.append(
      line(128, 46, 151, 86, pvMeasured && (pvKw ?? 0) > 0.01, "var(--ehx-data-estimated)"),
      box(10, 20, "PV", fmtVal(pvKw, pvState), "var(--ehx-data-estimated)", !pvMeasured),
    );
  }

  // Battery only if installed.
  if (showBattery) {
    const batMeasured = batteryState === "valid_measurement" || batteryState === "valid_measured_zero";
    const batLabel = batMeasured && socPct !== null && Number.isFinite(Number(socPct))
      ? `${fmtVal(batteryKw, batteryState)} · ${Number(socPct).toFixed(0)}%`
      : fmtVal(batteryKw, batteryState);
    svg.append(
      line(151, 98, 128, 140, batMeasured && Math.abs(batteryKw ?? 0) > 0.01, "var(--ehx-status-success)"),
      box(10, 114, t("Magazyn", "Battery"), batLabel, "var(--ehx-status-success)", !batMeasured),
    );
  }
  return svg;
}

export function renderForecastBandSvg({ points = [], lang = "en", unit = "kW" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const valid = points.filter((p) => p && typeof p.kw === "number" && Number.isFinite(p.kw));
  const width = 420;
  const height = 140;
  const pad = 20;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": t(`Wykres prognozy (${valid.length} punktów)`, `Forecast chart (${valid.length} points)`),
    class: "ehx-forecast-svg",
  });
  if (!valid.length) return svg;
  const highs = valid.map((p) => (typeof p.p90 === "number" ? p.p90 : p.kw));
  const maxVal = Math.max(0.5, ...highs);
  const xFor = (i) => pad + (i * (width - 2 * pad)) / Math.max(1, points.length - 1);
  const yFor = (v) => height - pad - (Math.max(0, v) / maxVal) * (height - 2 * pad);

  const hasBand = points.some((p) => p && typeof p.p10 === "number" && typeof p.p90 === "number");
  if (hasBand) {
    const upper = [];
    const lower = [];
    points.forEach((p, i) => {
      if (p && typeof p.kw === "number") {
        upper.push(`${xFor(i).toFixed(1)},${yFor(typeof p.p90 === "number" ? p.p90 : p.kw).toFixed(1)}`);
        lower.unshift(`${xFor(i).toFixed(1)},${yFor(typeof p.p10 === "number" ? p.p10 : p.kw).toFixed(1)}`);
      }
    });
    if (upper.length >= 2) {
      svg.append(svgEl("polygon", { points: [...upper, ...lower].join(" "), fill: "var(--ehx-data-forecast)", opacity: "0.2" }));
    }
  }
  const linePts = [];
  points.forEach((p, i) => {
    if (p && typeof p.kw === "number" && Number.isFinite(p.kw)) {
      linePts.push(`${xFor(i).toFixed(1)},${yFor(p.kw).toFixed(1)}`);
    }
  });
  if (linePts.length >= 2) {
    svg.append(svgEl("polyline", { points: linePts.join(" "), fill: "none", stroke: "var(--ehx-data-forecast)", "stroke-width": 2.2 }));
  }
  const maxLabel = svgEl("text", { x: pad, y: 12, "font-size": 10, fill: "var(--ehx-text-primary)" });
  maxLabel.textContent = `${maxVal.toFixed(2)} ${unit}`;
  svg.append(maxLabel);
  return svg;
}

export function renderThermalCurveSvg({ points = [], outdoorTempC = null, lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const valid = points.filter((p) => p && typeof p.outdoor_c === "number" && typeof p.demand_kw === "number");
  const width = 460;
  const height = 170;
  const pad = 28;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": t("Krzywa strat cieplnych budynku", "Building heat-loss curve"),
    class: "ehx-forecast-svg",
  });
  if (valid.length < 2) return svg;
  const minX = Math.min(...valid.map((p) => p.outdoor_c));
  const maxX = Math.max(...valid.map((p) => p.outdoor_c));
  const maxY = Math.max(1, ...valid.map((p) => p.demand_kw));
  const xFor = (x) => pad + ((x - minX) / Math.max(1, maxX - minX)) * (width - 2 * pad);
  const yFor = (y) => height - pad - (Math.max(0, y) / maxY) * (height - 2 * pad);

  svg.append(
    svgEl("line", { x1: pad, y1: height - pad, x2: width - pad, y2: height - pad, stroke: "var(--ehx-border)", "stroke-width": 1 }),
    svgEl("line", { x1: pad, y1: pad, x2: pad, y2: height - pad, stroke: "var(--ehx-border)", "stroke-width": 1 }),
  );
  const pts = valid.map((p) => `${xFor(p.outdoor_c).toFixed(1)},${yFor(p.demand_kw).toFixed(1)}`).join(" ");
  svg.append(svgEl("polyline", { points: pts, fill: "none", stroke: "var(--ehx-data-forecast)", "stroke-width": 2.4 }));
  for (const p of valid) {
    svg.append(svgEl("circle", { cx: xFor(p.outdoor_c).toFixed(1), cy: yFor(p.demand_kw).toFixed(1), r: 2.8, fill: "var(--ehx-accent-primary)" }));
  }
  if (typeof outdoorTempC === "number" && Number.isFinite(outdoorTempC) && outdoorTempC >= minX && outdoorTempC <= maxX) {
    const cx = xFor(outdoorTempC);
    svg.append(svgEl("line", { x1: cx, y1: pad, x2: cx, y2: height - pad, stroke: "var(--ehx-data-estimated)", "stroke-width": 1.6, "stroke-dasharray": "4 3" }));
  }
  const topLbl = svgEl("text", { x: pad + 4, y: 16, "font-size": 10, fill: "var(--ehx-text-secondary)" });
  topLbl.textContent = `${maxY.toFixed(1)} kW`;
  const xMinLbl = svgEl("text", { x: pad, y: height - 8, "font-size": 10, fill: "var(--ehx-text-secondary)" });
  xMinLbl.textContent = `${minX}°C`;
  const xMaxLbl = svgEl("text", { x: width - pad - 24, y: height - 8, "font-size": 10, fill: "var(--ehx-text-secondary)" });
  xMaxLbl.textContent = `${maxX}°C`;
  svg.append(topLbl, xMinLbl, xMaxLbl);
  return svg;
}

const PROVENANCE_DASH = {
  measured: "none",
  estimated: "2 3",
  forecast: "6 3",
  simulated: "4 2 1 2",
  proposed: "5 5",
};

const KIND_COLOR = {
  building: "var(--ehx-accent-primary)",
  room: "var(--ehx-status-information)",
  electricity_meter: "var(--ehx-accent-primary)",
  pv_inverter: "var(--ehx-data-estimated)",
  battery_storage: "var(--ehx-status-success)",
  heat_pump_hvac: "var(--ehx-data-forecast)",
  gas_boiler: "var(--ehx-data-estimated)",
  water_meter: "var(--ehx-data-forecast)",
  gas_meter: "var(--ehx-data-estimated)",
  ventilation: "var(--ehx-data-forecast)",
  ev_charger: "var(--ehx-data-simulated)",
  comfort_room: "var(--ehx-status-success)",
  lighting_zone: "var(--ehx-status-warning)",
  flexible_appliance: "var(--ehx-accent-primary)",
};

// Connected layers and fixed gutters keep every link outside unrelated cards.
// Coordinates are in CSS pixels at the default zoom, including on narrow cards.
export function layoutRelationships(nodes, edges, available = 720) {
  const width = Math.max(164, Math.floor(available));
  const byId = new Map(nodes.map(n => [n.id, n]));
  const adj = new Map(Array.from(byId.keys(), id => [id, new Set()]));
  const links = edges.filter(e => e.source_id !== e.target_id && adj.has(e.source_id) && adj.has(e.target_id));
  for (const e of links) {
    adj.get(e.source_id).add(e.target_id);
    adj.get(e.target_id).add(e.source_id);
  }
  const rank = n => n.kind === "building" ? 0 : n.kind === "room" ? 1 : 2;
  const order = (a, b) => rank(a) - rank(b) || adj.get(b.id).size - adj.get(a.id).size ||
    String(a.label || a.id).localeCompare(String(b.label || b.id)) || String(a.id).localeCompare(String(b.id));
  const ordered = Array.from(byId.values()).sort(order);
  const seen = new Set(), layers = [], isolated = [];
  for (const root of ordered) {
    if (seen.has(root.id)) continue;
    if (!adj.get(root.id).size && root.kind !== "building") {
      isolated.push(root);
      continue;
    }
    let layer = [root];
    seen.add(root.id);
    while (layer.length) {
      layers.push(layer);
      const next = [];
      for (const parent of layer) {
        const children = [];
        for (const id of adj.get(parent.id)) {
          if (seen.has(id)) continue;
          seen.add(id);
          children.push(byId.get(id));
        }
        next.push(...children.sort(order));
      }
      layer = next;
    }
  }
  if (isolated.length) layers.push(isolated);
  const margin = width < 400 ? 23 : 34, gap = 18, h = 64;
  const usable = width - 2 * margin;
  const columns = Math.max(1, Math.min(6, Math.floor((usable + gap) / (152 + gap))));
  const card = Math.min(224, (usable + gap) / columns - gap);
  const rects = new Map();
  let rows = 0;
  for (const layer of layers) {
    for (let k = 0; k < layer.length; k += columns) {
      const row = layer.slice(k, k + columns);
      const step = card + gap;
      row.forEach((node, i) => {
        const cx = width / 2 + (i - (row.length - 1) / 2) * step;
        rects.set(node.id, { node, row: rows, cx, x: cx - card / 2, width: card, height: h,
          top: [], bottom: [] });
      });
      rows++;
    }
  }
  // Give each link a distinct port, ordered by the opposite end of the edge.
  const paths = links.map(edge => {
    const a = rects.get(edge.source_id), b = rects.get(edge.target_id);
    const start = { rect: a, bottom: a.row < b.row, peer: b };
    const end = { rect: b, bottom: b.row < a.row, peer: a };
    for (const p of [start, end]) (p.bottom ? p.rect.bottom : p.rect.top).push(p);
    return { edge, start, end };
  });
  const bands = Array.from({ length: rows + 1 }, () => []);
  for (const rect of rects.values()) {
    for (const ports of [rect.top, rect.bottom]) {
      ports.sort((a, b) => a.peer.cx - b.peer.cx || a.peer.row - b.peer.row);
      const pitch = Math.min(22, (card - 32) / Math.max(1, ports.length - 1));
      ports.forEach((p, i) => {
        p.x = rect.cx + (i - (ports.length - 1) / 2) * pitch;
        p.band = rect.row + Number(p.bottom);
      });
    }
  }
  // Only horizontal segments with intersecting spans need separate tracks.
  function track(port, otherX) {
    const lo = Math.min(port.x, otherX), hi = Math.max(port.x, otherX);
    const lanes = bands[port.band];
    let lane = lanes.findIndex(ranges => ranges.every(([l, r]) => r + 10 < lo || l - 10 > hi));
    if (lane < 0) { lane = lanes.length; lanes.push([]); }
    lanes[lane].push([lo, hi]);
    return lane;
  }
  const rails = [[], []];
  for (const p of paths) {
    const a = p.start, b = p.end;
    if (a.band === b.band) {
      a.lane = b.lane = track(a, b.x);
    } else {
      const right = a.x + b.x > width;
      const side = rails[Number(right)];
      const lo = Math.min(a.band, b.band), hi = Math.max(a.band, b.band);
      let i = side.findIndex(r => r.every(([l, h]) => h < lo || l > hi));
      if (i < 0) { i = side.length; side.push([]); }
      side[i].push([lo, hi]);
      p.rail = { right, i, side };
      a.lane = track(a, right ? width : 0);
      b.lane = track(b, right ? width : 0);
    }
  }
  let y = 0;
  const bandY = bands.map((lanes, i) => {
    const space = lanes.length ? 32 + Math.min(100, (lanes.length - 1) * 8) : i && i < rows ? 18 : 14;
    const top = y;
    y += space + h;
    return { top, bottom: top + space, lane: n => top + 16 + (space - 32) * n / Math.max(1, lanes.length - 1) };
  });
  for (const rect of rects.values()) rect.y = bandY[rect.row].bottom;
  for (const p of paths) {
    const { start: a, end: b, rail } = p;
    const ay = bandY[a.band].lane(a.lane), by = bandY[b.band].lane(b.lane);
    const points = [[a.x, a.rect.y + (a.bottom ? h : 0)], [a.x, ay]];
    if (rail) {
      const delta = 6 + (margin - 13) * (rail.i + .5) / rail.side.length;
      const x = rail.right ? width - delta : delta;
      points.push([x, ay], [x, by]);
    }
    points.push([b.x, by], [b.x, b.rect.y + (b.bottom ? h + 2 : -2)]);
    p.points = points;
  }
  return { rects, paths, width, height: Math.max(40, y - h) };
}

function roundedLink(points) {
  const step = (a, b) => Math.sign(b - a) * Math.min(6, Math.abs(b - a) / 2);
  let d = "M" + points[0].join(" ");
  for (let i = 1; i < points.length - 1; i++) {
    const [x, y] = points[i], [u, v] = points[i - 1], [w, z] = points[i + 1];
    d += " L" + (x + step(x, u)) + " " + (y + step(y, v)) +
      " Q" + x + " " + y + " " + (x + step(x, w)) + " " + (y + step(y, z));
  }
  return d + " L" + points.at(-1).join(" ");
}

let graphSerial = 0;
export function renderRelationshipGraphSvg({
  nodes = [], edges = [], selectedId = null, selectedEdgeId = null, onSelect = null, onSelectEdge = null,
  zoom = 1, lang = "en", available = 720,
}) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const scale = Math.max(.6, Math.min(2.5, zoom));
  const { rects, paths, width, height } = layoutRelationships(nodes, edges, available / Math.min(1, scale));
  const svg = svgEl("svg", {
    viewBox: "0 0 " + width + " " + height, role: "group", class: "ehx-rel-svg",
    "aria-label": t("Schemat urządzeń i połączeń", "Devices and connections") +
      " · " + rects.size + t(" węzłów", " nodes") + " · " + paths.length + t(" połączeń", " links"),
  });
  svg.style.width = Math.ceil(width * scale) + "px";
  svg.style.height = Math.ceil(height * scale) + "px";
  if (!rects.size) {
    const empty = svgEl("text", { x: width / 2, y: 25, "font-size": 13, "text-anchor": "middle",
      fill: "var(--ehx-text-secondary)" });
    empty.textContent = t("Brak wyników", "No matches");
    svg.append(empty);
    return svg;
  }
  const key = "ehx-arrow-" + (++graphSerial);
  const defs = svgEl("defs");
  for (const active of [false, true]) {
    const marker = svgEl("marker", { id: key + Number(active), viewBox: "0 0 10 10", refX: 9, refY: 5,
      markerWidth: 7, markerHeight: 7, markerUnits: "userSpaceOnUse", orient: "auto" });
    marker.append(svgEl("path", { d: "M0 0 L10 5 L0 10 Z",
      fill: active ? "var(--ehx-data-estimated)" : "var(--ehx-text-secondary)" }));
    defs.append(marker);
  }
  svg.append(defs);
  function interactive(group, fn, item, description, selected) {
    const title = svgEl("title");
    title.textContent = description;
    group.append(title);
    if (!fn) return;
    group.setAttribute("role", "button");
    group.setAttribute("aria-label", description);
    group.setAttribute("aria-pressed", String(selected));
    group.setAttribute("tabindex", "0");
    group.addEventListener("click", () => fn(item));
    group.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fn(item);
      }
    });
  }
  const highlighted = svgEl("g");
  const peers = new Set();
  for (const { edge, start, end, points } of paths) {
    const chosen = selectedEdgeId != null && edge.rel_id === selectedEdgeId;
    const active = chosen || edge.source_id === selectedId || edge.target_id === selectedId;
    if (active) { peers.add(edge.source_id); peers.add(edge.target_id); }
    const group = svgEl("g", { class: "ehx-rel-edge", "data-edge": edge.rel_id || "" });
    const path = roundedLink(points);
    const evidence = edge.evidence;
    const dash = evidence === "physical_configured" ? "none" : evidence === "statistically_observed" ? "7 4" : "2 4";
    group.append(svgEl("path", { d: path, fill: "none", stroke: "transparent", "stroke-width": 12 }),
      svgEl("path", { d: path, fill: "none", stroke: active ? "var(--ehx-data-estimated)" : "var(--ehx-text-secondary)",
        "stroke-linecap": "round", "stroke-dasharray": dash, "stroke-width": active ? 2.4 : 1.5,
        opacity: active ? 1 : selectedEdgeId ? .35 : .72, "marker-end": "url(#" + key + Number(active) + ")" }));
    const name = r => r.node.label || r.node.id;
    interactive(group, onSelectEdge, edge, name(start.rect) + " → " + name(end.rect) +
      " · " + (edge.relation || edge.label || edge.medium || t("połączenie", "link")), chosen);
    (active ? highlighted : svg).append(group);
  }
  svg.append(highlighted);
  const ctx = document.createElement("canvas").getContext("2d");
  ctx.font = "600 13px system-ui, sans-serif";
  const measure = s => ctx.measureText(s).width;
  function lines(label, limit) {
    const result = [];
    let remaining = Array.from(label.trim());
    for (let line = 0; line < 2 && remaining.length; line++) {
      let n = 0;
      const suffix = line ? "…" : "";
      if (measure(remaining.join("")) <= limit) { result.push(remaining.join("")); break; }
      while (n < remaining.length && measure(remaining.slice(0, n + 1).join("") + suffix) <= limit) n++;
      const space = remaining.slice(0, n).lastIndexOf(" ");
      if (!line && space > n / 2) n = space;
      result.push(remaining.splice(0, Math.max(1, n)).join("").trim() + suffix);
      if (remaining[0] === " ") remaining.shift();
    }
    return result;
  }
  for (const r of rects.values()) {
    const node = r.node;
    const selected = node.id === selectedId, linked = peers.has(node.id);
    const color = KIND_COLOR[node.kind] || "var(--ehx-text-secondary)";
    const label = String(node.label || node.id);
    const g = svgEl("g", { class: "ehx-rel-node", "data-node": node.id, transform: "translate(" + r.x + " " + r.y + ")" });
    const count = r.top.length + r.bottom.length;
    const meta = (node.kind === "building" ? t("Budynek", "Building") : node.kind === "room" ?
      t("Pokój", "Room") : t("Urządzenie", "Device")) + " · " + count;
    interactive(g, onSelect, node, label + " · " + meta, selected);
    g.append(svgEl("rect", { width: r.width, height: r.height, rx: 14,
      fill: selected ? "var(--ehx-selected)" : "var(--ehx-card-background)",
      stroke: selected ? "var(--ehx-accent-primary)" : linked ? "var(--ehx-data-estimated)" : "var(--ehx-border)",
      "stroke-width": selected ? 2.5 : 1.5 }));
    g.append(svgEl("circle", { cx: 16, cy: 15, r: 4, fill: color }));
    const type = svgEl("text", { x: 26, y: 19, "font-size": 11, fill: "var(--ehx-text-secondary)" });
    type.textContent = meta;
    g.append(type);
    const words = lines(label, r.width - 26);
    words.forEach((text, i) => {
      const line = svgEl("text", { x: 12, y: words.length === 1 ? 45 : 37 + i * 18,
        "font-size": 13, "font-weight": 600, "font-family": "system-ui, sans-serif", fill: "var(--ehx-text-primary)" });
      line.textContent = text;
      g.append(line);
    });
    svg.append(g);
  }
  return svg;
}

// One ResizeObserver per mounted view. Rebuilding the inspector must preserve the user's scroll position.
export function relationshipCanvas(signal) {
  let current, redraw, lastWidth, left = 0, top = 0;
  const resize = new ResizeObserver(() => redraw?.());
  signal?.addEventListener("abort", () => { resize.disconnect(); current = redraw = null; }, { once: true });
  return (host, opts) => {
    if (signal?.aborted) return;
    if (current?.isConnected) { left = current.scrollLeft; top = current.scrollTop; }
    if (opts.reset) { left = 0; top = 0; }
    resize.disconnect();
    current = host;
    host.onscroll = () => {
      if (host === current && host.isConnected) { left = host.scrollLeft; top = host.scrollTop; }
    };
    lastWidth = 0;
    redraw = () => {
      const available = host.clientWidth - 12;
      if (available <= 0 || available === lastWidth || signal?.aborted) return;
      lastWidth = available;
      host.replaceChildren(renderInteractiveGraphSvg({ ...opts, available }));
    };
    redraw();
    host.scrollTo(left, top);
    resize.observe(host);
  };
}

export function renderGaugeSvg({ label = "", value = null, max = 100, unit = "%", state = "neutral" }) {
  const num = typeof value === "number" && Number.isFinite(value) ? Math.max(0, value) : null;
  const pct = num === null ? 0 : Math.min(1, num / Math.max(0.0001, Number(max) || 100));
  const r = 36;
  const cx = 52;
  const cy = 50;
  const circ = Math.PI * r;
  const color = state === "critical"
    ? "var(--ehx-status-critical)"
    : state === "warning"
      ? "var(--ehx-status-warning)"
      : state === "ok"
        ? "var(--ehx-status-success)"
        : "var(--ehx-accent-primary)";
  const svg = svgEl("svg", {
    viewBox: "0 0 104 72",
    role: "img",
    "aria-label": `${label}: ${num === null ? "—" : `${num.toFixed(1)} ${unit}`}`,
    class: "ehx-gauge-svg",
  });
  const arc = `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`;
  svg.append(svgEl("path", {
    d: arc, fill: "none", stroke: "var(--ehx-border)", "stroke-width": 8, "stroke-linecap": "round",
  }));
  if (num !== null) {
    svg.append(svgEl("path", {
      d: arc, fill: "none", stroke: color, "stroke-width": 8, "stroke-linecap": "round",
      "stroke-dasharray": `${(circ * pct).toFixed(1)} ${circ.toFixed(1)}`,
    }));
  }
  const valText = svgEl("text", {
    x: cx, y: cy - 4, "text-anchor": "middle", "font-size": 14, "font-weight": 700, fill: "var(--ehx-text-primary)",
  });
  valText.textContent = num === null ? "—" : `${num.toFixed(num < 10 ? 1 : 0)}${unit}`;
  const lblText = svgEl("text", {
    x: cx, y: 65, "text-anchor": "middle", "font-size": 9.5, fill: "var(--ehx-text-secondary)",
  });
  lblText.textContent = label.length > 16 ? `${label.slice(0, 15)}…` : label;
  svg.append(valText, lblText);
  return svg;
}

export function renderComparisonBarsSvg({ items = [], unit = "", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const valid = items.filter((it) => it && typeof it.value === "number" && Number.isFinite(it.value));
  const rowH = 26;
  const width = 420;
  const height = Math.max(40, valid.length * rowH + 16);
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": t(`Porównanie wartości (${valid.length})`, `Value comparison (${valid.length})`),
    class: "ehx-bars-svg",
  });
  if (!valid.length) return svg;
  const maxVal = Math.max(0.01, ...valid.map((it) => Math.abs(it.value)));
  valid.forEach((it, idx) => {
    const y = 10 + idx * rowH;
    const barW = (Math.abs(it.value) / maxVal) * 200;
    const prov = it.provenance || "measured";
    const stroke = prov === "estimated"
      ? "var(--ehx-data-estimated)"
      : prov === "forecast"
        ? "var(--ehx-data-forecast)"
        : prov === "simulated"
          ? "var(--ehx-data-simulated)"
          : "var(--ehx-data-measured)";
    const lbl = svgEl("text", { x: 4, y: y + 14, "font-size": 10.5, fill: "var(--ehx-text-primary)" });
    lbl.textContent = String(it.label || "").slice(0, 20);
    svg.append(lbl);
    svg.append(svgEl("rect", {
      x: 132, y: y + 4, width: Math.max(2, barW).toFixed(1), height: 14, rx: 4,
      fill: prov === "proposed" ? "none" : stroke,
      "fill-opacity": prov === "measured" ? "0.85" : "0.45",
      stroke, "stroke-width": 1.4, "stroke-dasharray": PROVENANCE_DASH[prov] || "none",
    }));
    const val = svgEl("text", { x: 340, y: y + 14, "font-size": 10.5, "font-weight": 600, fill: "var(--ehx-text-primary)" });
    val.textContent = `${it.value.toFixed(2)} ${unit}`.trim();
    svg.append(val);
  });
  return svg;
}

export function renderStrategyTimelineSvg({ candidates = [], bestIndex = null, currency = "PLN", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const valid = candidates
    .map((c, idx) => ({ ...c, idx, costNum: Number(c?.cost) }))
    .filter((c) => !c.reason && Number.isFinite(c.costNum));
  const width = 560;
  const height = 160;
  const padL = 42;
  const padR = 14;
  const padT = 22;
  const padB = 28;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": t(
      `Porównanie kosztów okien startowych (${valid.length} wariantów)`,
      `Start window cost comparison (${valid.length} options)`,
    ),
    class: "ehx-forecast-svg",
  });
  if (!valid.length) return svg;
  const minVal = Math.min(0, ...valid.map((v) => v.costNum));
  const maxVal = Math.max(0.01, ...valid.map((v) => v.costNum));
  const span = Math.max(0.01, maxVal - minVal);
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const zeroY = padT + (maxVal / span) * plotH;
  const barW = Math.max(4, Math.min(28, plotW / Math.max(1, valid.length) - 3));

  svg.append(svgEl("line", { x1: padL, y1: zeroY.toFixed(1), x2: width - padR, y2: zeroY.toFixed(1), stroke: "var(--ehx-border)", "stroke-width": 1.2 }));
  valid.forEach((item, i) => {
    const x = padL + (i * plotW) / Math.max(1, valid.length) + 1.5;
    const valY = padT + ((maxVal - item.costNum) / span) * plotH;
    const y = Math.min(zeroY, valY);
    const h = Math.max(2, Math.abs(valY - zeroY));
    const isBest = item.idx === bestIndex;
    const rect = svgEl("rect", {
      x: x.toFixed(1),
      y: y.toFixed(1),
      width: barW.toFixed(1),
      height: h.toFixed(1),
      rx: 3,
      fill: isBest ? "var(--ehx-status-success)" : "var(--ehx-accent-primary)",
      "fill-opacity": isBest ? "0.95" : "0.55",
    });
    const title = svgEl("title");
    title.textContent = `${item.start || `#${item.idx + 1}`}: ${item.costNum.toFixed(2)} ${currency}`;
    rect.append(title);
    svg.append(rect);
  });
  const topLbl = svgEl("text", { x: 4, y: padT + 8, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  topLbl.textContent = `${maxVal.toFixed(2)}`;
  const botLbl = svgEl("text", { x: 4, y: height - padB, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  botLbl.textContent = `${minVal.toFixed(2)} ${currency}`;
  const legend = svgEl("text", { x: padL, y: height - 8, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  legend.textContent = t("Zielony słupek = najkorzystniejsze okno startowe", "Green bar = lowest-cost valid start window");
  svg.append(topLbl, botLbl, legend);
  return svg;
}

export function renderMultiLoadGanttSvg({ schedule = [], stepMinutes = 30, horizonMinutes = 240, lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const rows = Array.isArray(schedule) ? schedule.filter((s) => s && Array.isArray(s.slots) && s.slots.length) : [];
  const width = 560;
  const rowH = 26;
  const padL = 132;
  const height = Math.max(48, rows.length * rowH + 28);
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": t(`Harmonogram urządzeń (${rows.length})`, `Multi-load schedule (${rows.length})`),
    class: "ehx-bars-svg",
  });
  if (!rows.length) return svg;
  const totalMin = Math.max(stepMinutes, horizonMinutes || 240);
  const plotW = width - padL - 12;
  rows.forEach((load, rIdx) => {
    const y = 8 + rIdx * rowH;
    const lbl = svgEl("text", { x: 4, y: y + 14, "font-size": 10, fill: "var(--ehx-text-primary)" });
    lbl.textContent = String(load.name || load.id || `Load ${rIdx + 1}`).slice(0, 18);
    svg.append(lbl);
    svg.append(svgEl("rect", {
      x: padL, y: y + 4, width: plotW, height: 14, rx: 3, fill: "var(--ehx-navigation-background)", stroke: "var(--ehx-border)", "stroke-width": 0.8,
    }));
    for (const slot of load.slots) {
      const start = Number(slot.start_minute ?? slot[0] ?? 0);
      const end = Number(slot.end_minute ?? slot[1] ?? start + stepMinutes);
      const x = padL + (Math.max(0, start) / totalMin) * plotW;
      const w = Math.max(3, ((Math.min(totalMin, end) - Math.max(0, start)) / totalMin) * plotW);
      svg.append(svgEl("rect", {
        x: x.toFixed(1), y: y + 4, width: w.toFixed(1), height: 14, rx: 3, fill: "var(--ehx-accent-primary)",
      }));
    }
  });
  const endLbl = svgEl("text", { x: width - 48, y: height - 6, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  endLbl.textContent = `${(totalMin / 60).toFixed(1)} h`;
  svg.append(endLbl);
  return svg;
}

export function renderUtilityBreakdownSvg({ utilities = {}, lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const items = Object.values(utilities || {}).map((u) => ({
    label: `${u.utility} (${u.unit || ""})`,
    value: Number(u.root_total_usage || 0),
    provenance: u.cost_status === "confirmed_tariff" ? "measured" : "estimated",
  }));
  if (!items.length) {
    const svg = svgEl("svg", {
      viewBox: "0 0 420 44",
      role: "img",
      "aria-label": t("Brak danych mediów", "No utility meter data"),
      class: "ehx-bars-svg",
    });
    const txt = svgEl("text", { x: 10, y: 26, "font-size": 11, fill: "var(--ehx-text-secondary)" });
    txt.textContent = t("Brak skonfigurowanych liczników mediów", "No utility meters configured");
    svg.append(txt);
    return svg;
  }
  return renderComparisonBarsSvg({ items, unit: "", lang });
}

export function renderSankeySvg({ sources = [], targets = [], unit = "kWh", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 520;
  const h = 200;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Diagram przepływu zasobów Sankey", "Resource conservation Sankey diagram"),
    class: "ehx-bars-svg",
  });
  // Independent normalization of both sides would conceal an energy imbalance.
  const sum = rows => rows.reduce((a, row) => Number.isFinite(row?.value) && row.value >= 0 ? a + row.value : NaN, 0);
  const sTotal = sum(sources), tTotal = sum(targets);
  if (!Number.isFinite(sTotal) || !Number.isFinite(tTotal) || !(sTotal > 0) ||
      Math.abs(sTotal - tTotal) > Number.EPSILON * Math.max(sTotal, tTotal) * (sources.length + targets.length)) {
    const warning = svgEl("text", { x: 16, y: 30, "font-size": 13, fill: "var(--ehx-text-secondary)" });
    warning.textContent = t("Brak uzgodnionego przepływu. Sprawdź dane i okres.", "No reconciled flow. Check the data and time window.");
    svg.setAttribute("aria-label", warning.textContent);
    svg.append(warning);
    return svg;
  }
  const sList = sources.filter(x => x.value > 0);
  const tList = targets.filter(x => x.value > 0);
  const span = Math.min(100, (h - 20) / Math.max(sList.length, tList.length) - 4);
  const number = new Intl.NumberFormat(lang, { maximumSignificantDigits: 9 });
  const color = "var(--ehx-accent-primary)";
  svg.append(svgEl("rect", { x: 254, y: (h - span) / 2, width: 12, height: span, rx: 2, fill: color }));
  const side = (items, incoming) => {
    let edge = (h - span) / 2;
    items.forEach((item, i) => {
      const thickness = (item.value / sTotal) * span;
      const y = 10 + (i + 0.5) * (h - 20) / items.length;
      const mid = edge + thickness / 2;
      const path = svgEl("path", {
        d: incoming ? `M 138 ${y} C 198 ${y}, 194 ${mid}, 254 ${mid}`
          : `M 266 ${mid} C 326 ${mid}, 322 ${y}, 382 ${y}`,
        fill: "none", stroke: color, "stroke-width": thickness, opacity: 0.5,
      });
      const tooltip = svgEl("title");
      tooltip.textContent = `${item.label} · ${item.value} ${unit}`;
      path.append(tooltip);
      svg.append(path);
      for (const [offset, text] of [[-2, item.label], [12, number.format(item.value) + " " + unit]]) {
        const label = svgEl("text", { x: incoming ? 126 : 394, y: y + offset, "font-size": 11,
          "text-anchor": incoming ? "end" : "start", fill: "var(--ehx-text-primary)" });
        label.textContent = text;
        svg.append(label);
      }
      edge += thickness;
    });
  };
  side(sList, true);
  side(tList, false);
  return svg;
}

export function renderHeatmapSvg({ rows = [], lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const cols = Math.max(1, ...rows.map((r) => (r.days || []).length));
  const cellW = 14;
  const cellH = 18;
  const padL = 120;
  const w = padL + cols * (cellW + 2) + 46;
  const h = Math.max(48, rows.length * (cellH + 4) + 20);
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Mapa dostępności czujników", "Sensor availability heatmap"),
    class: "ehx-bars-svg",
  });
  rows.forEach((row, ri) => {
    const y = 10 + ri * (cellH + 4);
    const lbl = svgEl("text", { x: 4, y: y + 13, "font-size": 10, fill: "var(--ehx-text-primary)" });
    lbl.textContent = String(row.group || "").slice(0, 16);
    svg.append(lbl);
    (row.days || []).forEach((val, ci) => {
      const color = val >= 0.99 ? "var(--ehx-status-success)" : val >= 0.9 ? "var(--ehx-data-estimated)" : val >= 0.8 ? "var(--ehx-data-forecast)" : "var(--ehx-status-critical)";
      svg.append(svgEl("rect", { x: padL + ci * (cellW + 2), y, width: cellW, height: cellH, rx: 3, fill: color }));
    });
    const pct = svgEl("text", { x: padL + cols * (cellW + 2) + 4, y: y + 13, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
    pct.textContent = `${Math.round((row.mean_ratio || 0) * 100)}%`;
    svg.append(pct);
  });
  return svg;
}

export function renderHistogramSvg({ counts = [], minLabel = "", maxLabel = "", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 360;
  const h = 120;
  const pad = 22;
  const maxC = Math.max(1, ...counts);
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Histogram błędów resztowych", "Residual error histogram"),
    class: "ehx-forecast-svg",
  });
  const bw = (w - 2 * pad) / Math.max(1, counts.length);
  counts.forEach((c, i) => {
    const bh = (c / maxC) * (h - 2 * pad);
    svg.append(svgEl("rect", { x: pad + i * bw + 3, y: h - pad - bh, width: Math.max(4, bw - 6), height: Math.max(2, bh), rx: 3, fill: "var(--ehx-data-estimated)" }));
  });
  const l1 = svgEl("text", { x: pad, y: h - 6, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  l1.textContent = String(minLabel);
  const l2 = svgEl("text", { x: w - pad - 24, y: h - 6, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  l2.textContent = String(maxLabel);
  svg.append(l1, l2);
  return svg;
}

export function renderTornadoSvg({ tornado = [], currency = "EUR", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 480;
  const rowH = 30;
  const h = Math.max(60, tornado.length * rowH + 24);
  const cx = 290;
  const maxAbs = Math.max(1, ...tornado.flatMap((x) => [Math.abs(x.low_delta_npv || 0), Math.abs(x.high_delta_npv || 0)]));
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Analiza wrażliwości Tornado NPV", "NPV sensitivity tornado chart"),
    class: "ehx-bars-svg",
  });
  svg.append(svgEl("line", { x1: cx, y1: 10, x2: cx, y2: h - 10, stroke: "var(--ehx-border)", "stroke-width": 1.2 }));
  tornado.forEach((row, i) => {
    const y = 14 + i * rowH;
    const lbl = svgEl("text", { x: 4, y: y + 14, "font-size": 10, fill: "var(--ehx-text-primary)" });
    lbl.textContent = String(row.parameter || "").slice(0, 22);
    svg.append(lbl);
    const loW = (Math.abs(row.low_delta_npv || 0) / maxAbs) * 140;
    const hiW = (Math.abs(row.high_delta_npv || 0) / maxAbs) * 140;
    svg.append(svgEl("rect", { x: (row.low_delta_npv || 0) < 0 ? cx - loW : cx, y: y + 4, width: Math.max(2, loW), height: 14, rx: 3, fill: "var(--ehx-status-critical)", opacity: "0.75" }));
    svg.append(svgEl("rect", { x: (row.high_delta_npv || 0) >= 0 ? cx : cx - hiW, y: y + 4, width: Math.max(2, hiW), height: 14, rx: 3, fill: "var(--ehx-status-success)", opacity: "0.8" }));
    const val = svgEl("text", { x: cx + hiW + 6, y: y + 14, "font-size": 9, fill: "var(--ehx-text-secondary)" });
    val.textContent = `${row.high_delta_npv >= 0 ? "+" : ""}${Math.round(row.high_delta_npv)} ${currency}`;
    svg.append(val);
  });
  return svg;
}

export function renderCashflowCurveSvg({ cumulative = [], currency = "EUR", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 520;
  const h = 155;
  const pad = 32;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Skumulowany zdyskontowany przepływ pieniężny", "Cumulative discounted cash flow"),
    class: "ehx-forecast-svg",
  });
  if (cumulative.length < 2) return svg;
  const minV = Math.min(0, ...cumulative);
  const maxV = Math.max(1, ...cumulative);
  const span = Math.max(1, maxV - minV);
  const xFor = (i) => pad + (i / (cumulative.length - 1)) * (w - 2 * pad);
  const yFor = (v) => h - pad - ((v - minV) / span) * (h - 2 * pad);
  const zY = yFor(0);
  svg.append(svgEl("line", { x1: pad, y1: zY, x2: w - pad, y2: zY, stroke: "var(--ehx-border)", "stroke-width": 1.2, "stroke-dasharray": "4 3" }));
  const pts = cumulative.map((v, i) => `${xFor(i).toFixed(1)},${yFor(v).toFixed(1)}`).join(" ");
  svg.append(svgEl("polyline", { points: pts, fill: "none", stroke: "var(--ehx-accent-primary)", "stroke-width": 2.4 }));
  const top = svgEl("text", { x: pad, y: 16, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  top.textContent = `${Math.round(maxV)} ${currency}`;
  const bot = svgEl("text", { x: pad, y: h - 8, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  bot.textContent = `${Math.round(minV)} ${currency} · ${cumulative.length - 1}y`;
  svg.append(top, bot);
  return svg;
}

export function renderParetoSvg({ strategies = [], lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 460;
  const h = 165;
  const pad = 32;
  const svg = svgEl("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": t("Granica Pareto: koszt vs komfort", "Pareto frontier: cost vs comfort"), class: "ehx-forecast-svg" });
  const pts = strategies.filter((s) => Number.isFinite(Number(s.cost)) && Number.isFinite(Number(s.comfort)));
  if (!pts.length) return svg;
  const minX = Math.min(...pts.map((p) => Number(p.cost)));
  const maxX = Math.max(minX + 1, ...pts.map((p) => Number(p.cost)));
  const xFor = (x) => pad + ((x - minX) / (maxX - minX)) * (w - 2 * pad);
  const yFor = (y) => h - pad - (Math.max(0, Math.min(100, y)) / 100) * (h - 2 * pad);
  svg.append(
    svgEl("line", { x1: pad, y1: h - pad, x2: w - pad, y2: h - pad, stroke: "var(--ehx-border)" }),
    svgEl("line", { x1: pad, y1: pad, x2: pad, y2: h - pad, stroke: "var(--ehx-border)" }),
  );
  for (const p of pts) {
    const cx = xFor(Number(p.cost)), cy = yFor(Number(p.comfort));
    const col = p.selected ? "var(--ehx-status-success)" : p.rejected ? "var(--ehx-status-critical)" : "var(--ehx-accent-primary)";
    const c = svgEl("circle", { cx, cy, r: p.selected ? 9 : 6, fill: col, opacity: p.rejected ? "0.45" : "0.85" });
    const title = svgEl("title");
    title.textContent = `${p.label}: ${p.cost} / comfort ${p.comfort}`;
    c.append(title);
    svg.append(c);
    const lbl = svgEl("text", { x: cx + 10, y: cy + 3, "font-size": 9.5, fill: "var(--ehx-text-primary)" });
    lbl.textContent = String(p.label || "");
    svg.append(lbl);
  }
  return svg;
}

export function renderScatterSvg({ points = [], xLabel = "X", yLabel = "Y", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 440, h = 150, pad = 28;
  const svg = svgEl("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": t("Wykres rozrzutu czujników", "Sensor consistency scatter plot"), class: "ehx-forecast-svg" });
  const valid = points.filter((p) => Number.isFinite(Number(p.x)) && Number.isFinite(Number(p.y)));
  if (!valid.length) return svg;
  const minX = Math.min(...valid.map((p) => Number(p.x))), maxX = Math.max(minX + 1, ...valid.map((p) => Number(p.x)));
  const minY = Math.min(...valid.map((p) => Number(p.y))), maxY = Math.max(minY + 1, ...valid.map((p) => Number(p.y)));
  for (const p of valid) {
    const cx = pad + ((Number(p.x) - minX) / (maxX - minX)) * (w - 2 * pad);
    const cy = h - pad - ((Number(p.y) - minY) / (maxY - minY)) * (h - 2 * pad);
    svg.append(svgEl("circle", { cx, cy, r: p.outlier ? 5 : 3.5, fill: p.outlier ? "var(--ehx-status-critical)" : "var(--ehx-data-estimated)" }));
  }
  const xl = svgEl("text", { x: w / 2, y: h - 6, "text-anchor": "middle", "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  xl.textContent = xLabel;
  const yl = svgEl("text", { x: 6, y: 14, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  yl.textContent = yLabel;
  svg.append(xl, yl);
  return svg;
}

export function renderHydraulicTopologySvg({ lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const svg = svgEl("svg", { viewBox: "0 0 500 120", role: "img", "aria-label": t("Schemat obiegu hydraulicznego i CWU", "Hydraulic and DHW schematic"), class: "ehx-bars-svg" });
  const box = (x, label, stroke) => {
    svg.append(svgEl("rect", { x, y: 34, width: 108, height: 50, rx: 9, fill: "var(--ehx-card-background)", stroke, "stroke-width": 2 }));
    const tx = svgEl("text", { x: x + 54, y: 63, "text-anchor": "middle", "font-size": 10.5, fill: "var(--ehx-text-primary)", "font-weight": 600 });
    tx.textContent = label;
    svg.append(tx);
  };
  svg.append(
    svgEl("line", { x1: 124, y1: 59, x2: 196, y2: 59, stroke: "var(--ehx-data-estimated)", "stroke-width": 2.4 }),
    svgEl("line", { x1: 304, y1: 59, x2: 376, y2: 59, stroke: "var(--ehx-data-forecast)", "stroke-width": 2.4 }),
  );
  box(16, t("Woda pitna", "Potable Supply"), "var(--ehx-data-estimated)");
  box(196, t("Zasobnik CWU", "DHW Cylinder"), "var(--ehx-data-forecast)");
  box(376, t("Punkty poboru", "Fixtures"), "var(--ehx-status-success)");
  const note = svgEl("text", { x: 250, y: 106, "text-anchor": "middle", "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  note.textContent = t("Obieg pitny fizycznie rozdzielony od obiegu grzewczego", "Potable loop strictly isolated from closed-loop heating");
  svg.append(note);
  return svg;
}

export function renderFuelTopologySvg({ lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const svg = svgEl("svg", { viewBox: "0 0 500 120", role: "img", "aria-label": t("Schemat zasilania paliwem i kotła", "Fuel supply and boiler schematic"), class: "ehx-bars-svg" });
  const box = (x, label, stroke) => {
    svg.append(svgEl("rect", { x, y: 34, width: 108, height: 50, rx: 9, fill: "var(--ehx-card-background)", stroke, "stroke-width": 2 }));
    const tx = svgEl("text", { x: x + 54, y: 63, "text-anchor": "middle", "font-size": 10.5, fill: "var(--ehx-text-primary)", "font-weight": 600 });
    tx.textContent = label;
    svg.append(tx);
  };
  svg.append(
    svgEl("line", { x1: 124, y1: 59, x2: 196, y2: 59, stroke: "var(--ehx-data-forecast)", "stroke-width": 2.4 }),
    svgEl("line", { x1: 304, y1: 59, x2: 376, y2: 59, stroke: "var(--ehx-status-critical)", "stroke-width": 2.4 }),
  );
  box(16, t("Zbiornik / Gaz", "Fuel Supply"), "var(--ehx-data-forecast)");
  box(196, t("Zawór / Kocioł", "Boiler & Safety"), "var(--ehx-accent-primary)");
  box(376, t("Obieg ciepła", "Heat Loop"), "var(--ehx-status-critical)");
  const note = svgEl("text", { x: 250, y: 106, "text-anchor": "middle", "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  note.textContent = t("Zabezpieczenia spalania i zaworu pozostają sprzętowo niezależne", "Combustion and gas shutoff interlocks remain hardware-independent");
  svg.append(note);
  return svg;
}

export function renderConfidenceRibbonSvg({ points = [], unit = "kW", lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const w = 560, h = 175, pad = 34;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": t("Wykres przebiegu z pasmem niepewności P10-P90", "Time-series chart with P10-P90 confidence ribbon"),
    class: "ehx-forecast-svg",
  });
  if (!points.length) return svg;
  const vals = [];
  for (const p of points) {
    for (const k of ["actual", "forecast", "p10", "p50", "p90"]) {
      if (typeof p[k] === "number" && Number.isFinite(p[k])) vals.push(p[k]);
    }
  }
  if (!vals.length) return svg;
  const minV = Math.min(...vals), maxV = Math.max(minV + 0.1, ...vals);
  const xFor = (i) => pad + (points.length === 1 ? 0.5 : i / (points.length - 1)) * (w - 2 * pad);
  const yFor = (v) => h - pad - ((v - minV) / (maxV - minV)) * (h - 2 * pad);

  svg.append(
    svgEl("line", { x1: pad, y1: h - pad, x2: w - pad, y2: h - pad, stroke: "var(--ehx-border)" }),
    svgEl("line", { x1: pad, y1: pad, x2: pad, y2: h - pad, stroke: "var(--ehx-border)" }),
  );
  // Shaded P10-P90 confidence band (only when actual model intervals exist)
  const ribbonPts = points.map((p, i) => (typeof p.p10 === "number" && typeof p.p90 === "number" ? { i, lo: p.p10, hi: p.p90 } : null)).filter(Boolean);
  if (ribbonPts.length >= 2) {
    const upper = ribbonPts.map((r) => `${xFor(r.i).toFixed(1)},${yFor(r.hi).toFixed(1)}`);
    const lower = [...ribbonPts].reverse().map((r) => `${xFor(r.i).toFixed(1)},${yFor(r.lo).toFixed(1)}`);
    svg.append(svgEl("polygon", { points: [...upper, ...lower].join(" "), fill: "var(--ehx-data-forecast)", opacity: "0.20" }));
  }
  const actPts = points.map((p, i) => (typeof p.actual === "number" ? `${xFor(i).toFixed(1)},${yFor(p.actual).toFixed(1)}` : null)).filter(Boolean);
  if (actPts.length >= 2) {
    svg.append(svgEl("polyline", { points: actPts.join(" "), fill: "none", stroke: "var(--ehx-data-measured)", "stroke-width": 2.4 }));
  }
  const fcPts = points.map((p, i) => {
    const v = typeof p.p50 === "number" ? p.p50 : p.forecast;
    return typeof v === "number" ? `${xFor(i).toFixed(1)},${yFor(v).toFixed(1)}` : null;
  }).filter(Boolean);
  if (fcPts.length >= 2) {
    svg.append(svgEl("polyline", { points: fcPts.join(" "), fill: "none", stroke: "var(--ehx-data-forecast)", "stroke-width": 2.2, "stroke-dasharray": "5 3" }));
  }
  const yMaxL = svgEl("text", { x: 4, y: pad + 4, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  yMaxL.textContent = `${maxV.toFixed(1)} ${unit}`;
  const yMinL = svgEl("text", { x: 4, y: h - pad, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  yMinL.textContent = `${minV.toFixed(1)}`;
  const leg = svgEl("text", { x: w - pad, y: 15, "text-anchor": "end", "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  leg.textContent = t("— pomiar   -- prognoza   ░ P10–P90", "— measured   -- forecast   ░ P10–P90");
  svg.append(yMaxL, yMinL, leg);
  return svg;
}

export function renderThreePhaseSvg({ phases = [], isThreePhase = false, lang = "en" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const list = isThreePhase ? phases.slice(0, 3) : phases.slice(0, 1);
  const w = 480, h = 135;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${w} ${h}`,
    role: "img",
    "aria-label": isThreePhase ? t("Rozkład mocy faz L1/L2/L3", "Three-phase L1/L2/L3 power balance") : t("Pomiar jednofazowy", "Single-phase measurement"),
    class: "ehx-bars-svg",
  });
  if (!list.length) return svg;
  const maxAbs = Math.max(100, ...list.map((p) => Math.abs(Number(p.power_w || 0))));
  const bw = isThreePhase ? 110 : 220;
  list.forEach((p, idx) => {
    const x = 34 + idx * (isThreePhase ? 148 : 0);
    const pw = Number(p.power_w || 0);
    const barW = (Math.abs(pw) / maxAbs) * bw;
    const col = pw >= 0 ? "var(--ehx-data-estimated)" : "var(--ehx-status-success)";
    svg.append(
      svgEl("rect", { x, y: 34, width: bw, height: 22, rx: 5, fill: "var(--ehx-navigation-background)", stroke: "var(--ehx-border)" }),
      svgEl("rect", { x, y: 34, width: Math.max(2, barW), height: 22, rx: 5, fill: col, opacity: "0.85" }),
    );
    const lbl = svgEl("text", { x, y: 24, "font-size": 11, "font-weight": 700, fill: "var(--ehx-text-primary)" });
    lbl.textContent = `${p.phase || `L${idx + 1}`}: ${Math.round(pw)} W`;
    const meta = svgEl("text", { x, y: 74, "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
    meta.textContent = `${p.voltage_v != null ? `${p.voltage_v} V` : "—"} · ${p.current_a != null ? `${p.current_a} A` : "—"}`;
    svg.append(lbl, meta);
  });
  const note = svgEl("text", { x: 240, y: 112, "text-anchor": "middle", "font-size": 9.5, fill: "var(--ehx-text-secondary)" });
  note.textContent = isThreePhase
    ? t("Pomiary fazowe (niezależne od zasad bilansowania dostawcy)", "Physical per-phase readings (distinct from supplier netting rules)")
    : t("Instalacja jednofazowa (brak sztucznych faz L2/L3)", "Single-phase installation (L2/L3 not fabricated)");
  svg.append(note);
  return svg;
}

export function renderInteractiveGraphSvg({
  nodes = [], edges = [], filterDomain = "all",
  selectedId = null, selectedEdgeId = null, onSelect = null, onSelectEdge = null,
  zoom = 1, available = 720, lang = "en",
}) {
  const domains = { heat: "thermal", air: "ventilation", control: "logical", data: "logical" };
  const visEdges = filterDomain === "all" ? edges : edges.filter(e => {
    const medium = e.domain || e.medium;
    return (domains[medium] || medium) === filterDomain;
  });
  const keep = new Set(visEdges.flatMap(e => [e.source_id || e.source, e.target_id || e.target]));
  return renderRelationshipGraphSvg({
    nodes: filterDomain === "all" ? nodes : nodes.filter(n => keep.has(n.id)),
    edges: visEdges.map((e) => ({
      ...e,
      rel_id: e.rel_id || e.edge_id,
      source_id: e.source_id || e.source,
      target_id: e.target_id || e.target,
      evidence: e.evidence || (e.kind === "statistical_correlation" ? "statistically_observed" : e.kind),
    })),
    selectedId, selectedEdgeId, onSelect, onSelectEdge, zoom, available, lang,
  });
}
