// Complete Interactive 2D Floor Plan Studio (Alpha.9, Package C).
// Supports: arbitrary concave polygon drawing, vertex dragging, insert/delete vertex,
// room split, door & window placement on walls, 2-point scale calibration, ortho lock,
// snap-to-grid, zoom/pan, multi-floor create/rename/duplicate/delete, local background
// reference image, inline HA entity picker, undo/redo, JSON import/export, draft/publish/rollback.
const SVG_NS = "http://www.w3.org/2000/svg";
function elSvg(tag, attrs = {}) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

// A vertex average can fall on a re-entrant corner or outside the room.
// Search interior horizontal spans, keeping clear of edge dimensions and symbols.
export function roomLabelPosition(points, symbols, width) {
  const ys = points.map(p => p[1]);
  const top = Math.min(...ys), height = Math.max(...ys) - top;
  let best = null;
  for (let row = 1; row < 16; row++) {
    const y = top + row * height / 16;
    if (y - top < 12 || top + height - y < 16) continue;
    const cuts = [];
    for (let i = 0; i < points.length; i++) {
      const [x0, y0] = points[i], [x1, y1] = points[(i + 1) % points.length];
      if ((y0 > y) !== (y1 > y)) cuts.push(x0 + (y - y0) * (x1 - x0) / (y1 - y0));
    }
    cuts.sort((a, b) => a - b);
    for (let i = 0; i + 1 < cuts.length; i += 2) {
      const left = cuts[i] + 14, right = cuts[i + 1] - 14;
      if (right - left < 18) continue;
      const x = (left + right) / 2;
      const span = Math.min(width, right - left);
      let clearance = Math.min(y - top, top + height - y);
      for (const [px, py] of points) {
        if (Math.abs(px - x) <= span / 2 + 14) clearance = Math.min(clearance, Math.abs(y - py));
      }
      if (symbols.some(([sx, sy]) => Math.abs(sx - x) <= span / 2 + 10 && Math.abs(sy - y) < 17)) continue;
      const score = Math.min(42, clearance) + 2 * span - Math.abs(row - 8);
      if (!best || score > best.score) best = { x, y, span, score };
    }
  }
  return best;
}

export function mountFloorPlanStudio({ root, call, signal, lang, plan, discoveredEntities = [], onPlanChange, onPreview3D }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };

  let state = JSON.parse(JSON.stringify(plan || {
    schema_version: 2, optional: true, scale_m_per_px: 0.025, orientation_deg: 0,
    roof: { type: "gable", pitch_deg: 28 },
    floors: [{ floor_id: "floor_0", name: t("Parter", "Ground Floor"), elevation_m: 0, ceiling_height_m: 2.7, rooms: [], equipment: [], sensors: [] }],
  }));
  if (!state.floors?.length) {
    state.floors = [{ floor_id: "floor_0", name: t("Parter", "Ground Floor"), elevation_m: 0, ceiling_height_m: 2.7, rooms: [], equipment: [], sensors: [] }];
  }

  const undoStack = [];
  const redoStack = [];
  let floorIdx = 0;
  let tool = "select"; // select | polygon | rect | door | window | equipment | sensor | scale
  let selectedId = null;
  let draftPoly = [];
  let scalePts = [];
  let snap = true;
  let ortho = false;
  let zoom = 1.0;
  let bgDataUrl = null;
  let bgOpacity = 0.35;
  let notice = "";
  let validationErrors = [];
  let dragVertex = null; // { roomId, vIdx }

  const PX = 34; // display pixels per meter at zoom=1
  const pushUndo = () => {
    undoStack.push(JSON.stringify(state));
    if (undoStack.length > 30) undoStack.shift();
    redoStack.length = 0;
  };
  const activeFloor = () => state.floors[floorIdx] || state.floors[0];
  const polyArea = (pts) => {
    if (!Array.isArray(pts) || pts.length < 3) return 0;
    let s = 0;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      s += a[0] * b[1] - b[0] * a[1];
    }
    return Math.abs(s) * 0.5;
  };
  const snapPt = (x, y, ref = null) => {
    let sx = x, sy = y;
    if (ortho && ref) {
      if (Math.abs(sx - ref[0]) >= Math.abs(sy - ref[1])) sy = ref[1];
      else sx = ref[0];
    }
    if (snap) { sx = Math.round(sx * 4) / 4; sy = Math.round(sy * 4) / 4; }
    return [Number(sx.toFixed(2)), Number(sy.toFixed(2))];
  };
  const findRoom = (rid) => (activeFloor().rooms || []).find((r) => r.room_id === rid);

  function nearestWall(room, xm, ym) {
    const pts = room.polygon || [];
    let best = { wall_index: 0, dist: Infinity, offset_m: 0.5, len: 1 };
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy);
      if (len < 0.2) continue;
      const proj = Math.max(0, Math.min(len, ((xm - a[0]) * dx + (ym - a[1]) * dy) / len));
      const cx = a[0] + (dx / len) * proj, cy = a[1] + (dy / len) * proj;
      const dist = Math.hypot(xm - cx, ym - cy);
      if (dist < best.dist) best = { wall_index: i, dist, offset_m: proj, len };
    }
    return best;
  }

  function finishPolygon() {
    if (draftPoly.length < 3) { notice = t("Dodaj co najmniej 3 wierzchołki.", "Add at least 3 vertices."); draw(); return; }
    pushUndo();
    const fl = activeFloor();
    fl.rooms = fl.rooms || [];
    const n = fl.rooms.length + 1;
    const rid = `room_${fl.floor_id}_${n}`;
    fl.rooms.push({
      room_id: rid, name: `${t("Pokój", "Room")} ${n}`,
      wall_thickness_m: 0.24, ceiling_height_m: fl.ceiling_height_m || 2.7,
      thermal_zone: "zone_default", material: "brick_insulated",
      polygon: draftPoly, doors: [], windows: [], entity_bindings: {},
    });
    selectedId = rid;
    draftPoly = [];
    tool = "select";
    onPlanChange?.(state);
    draw();
  }

  function draw() {
    if (signal?.aborted) return;
    root.replaceChildren();
    const wrap = add(root, "section", "", "card compact");
    const head = add(wrap, "div", "", "section-head");
    add(head, "h3", t("Studio rzutu 2D — edytor wielokątów i otworów", "2D Floor Plan Studio — Polygon & Opening Editor"));
    add(head, "span", t(`Skala: ${(state.scale_m_per_px || 0.025).toFixed(4)} m/px`, `Scale: ${(state.scale_m_per_px || 0.025).toFixed(4)} m/px`), "ehx-badge");

    // Tool row 1: Drawing & Editing
    const bar = add(wrap, "div", "", "fp-toolbar");
    for (const [id, pl, en] of [
      ["select", "Wybierz / Wierzchołki", "Select / Drag"],
      ["polygon", "Rysuj wielokąt", "Draw Polygon"],
      ["rect", "+ Pokój prost.", "+ Rect Room"],
      ["door", "+ Drzwi", "+ Door"],
      ["window", "+ Okno", "+ Window"],
      ["equipment", "+ Urządzenie", "+ Equipment"],
      ["sensor", "+ Czujnik", "+ Sensor"],
      ["scale", "Kalibruj skalę", "Calibrate Scale"],
    ]) {
      const b = add(bar, "button", t(pl, en), tool === id ? "primary" : "");
      b.id = `fp-tool-${id}`;
      b.type = "button";
      b.onclick = () => { tool = id; if (id !== "polygon") draftPoly = []; if (id !== "scale") scalePts = []; draw(); };
    }
    if (tool === "polygon" && draftPoly.length >= 3) {
      const closeBtn = add(bar, "button", t("Zamknij pokój", "Close Room"), "primary");
      closeBtn.id = "fp-close-poly"; closeBtn.type = "button"; closeBtn.onclick = finishPolygon;
    }

    // Tool row 2: Floors, Undo/Redo, Snap/Ortho, Zoom, Auto-3D
    const bar2 = add(wrap, "div", "", "fp-toolbar");
    const fSel = add(bar2, "select");
    fSel.id = "fp-floor-select";
    state.floors.forEach((f, idx) => fSel.add(new Option(`${f.name || f.floor_id} (${f.elevation_m ?? 0} m)`, String(idx))));
    fSel.value = String(floorIdx);
    fSel.onchange = () => { floorIdx = Number(fSel.value); selectedId = null; draw(); };

    const addFl = add(bar2, "button", t("+ Piętro", "+ Floor")); addFl.type = "button";
    addFl.onclick = () => {
      pushUndo();
      const idx = state.floors.length;
      state.floors.push({ floor_id: `floor_${idx}`, name: `${t("Piętro", "Floor")} ${idx}`, elevation_m: idx * 3.0, ceiling_height_m: 2.7, rooms: [], equipment: [], sensors: [] });
      floorIdx = idx; draw();
    };
    const dupFl = add(bar2, "button", t("Duplikuj piętro", "Duplicate")); dupFl.type = "button";
    dupFl.onclick = () => {
      pushUndo();
      const copy = JSON.parse(JSON.stringify(activeFloor()));
      const idx = state.floors.length;
      copy.floor_id = `floor_${idx}`;
      copy.name = `${copy.name} (kopia)`;
      copy.elevation_m = Number(copy.elevation_m || 0) + 3.0;
      copy.rooms = (copy.rooms || []).map((r, ri) => ({ ...r, room_id: `room_${idx}_${ri + 1}` }));
      state.floors.push(copy); floorIdx = idx; draw();
    };
    const delFl = add(bar2, "button", t("Usuń piętro", "Delete Floor")); delFl.type = "button"; delFl.disabled = state.floors.length <= 1;
    delFl.onclick = () => {
      if (state.floors.length <= 1) return;
      pushUndo(); state.floors.splice(floorIdx, 1); floorIdx = Math.max(0, floorIdx - 1); draw();
    };
    const undoBtn = add(bar2, "button", t("Cofnij", "Undo")); undoBtn.type = "button"; undoBtn.disabled = !undoStack.length;
    undoBtn.onclick = () => { if (!undoStack.length) return; redoStack.push(JSON.stringify(state)); state = JSON.parse(undoStack.pop()); draw(); };
    const redoBtn = add(bar2, "button", t("Ponów", "Redo")); redoBtn.type = "button"; redoBtn.disabled = !redoStack.length;
    redoBtn.onclick = () => { if (!redoStack.length) return; undoStack.push(JSON.stringify(state)); state = JSON.parse(redoStack.pop()); draw(); };
    const sLbl = add(bar2, "label", "", "toggle");
    const sChk = add(sLbl, "input"); sChk.type = "checkbox"; sChk.checked = snap; sChk.onchange = () => { snap = sChk.checked; };
    add(sLbl, "span", t("Siatka", "Snap"));
    const oLbl = add(bar2, "label", "", "toggle");
    const oChk = add(oLbl, "input"); oChk.type = "checkbox"; oChk.checked = ortho; oChk.onchange = () => { ortho = oChk.checked; };
    add(oLbl, "span", t("Orto", "Ortho"));
    const zIn = add(bar2, "button", "+"); zIn.type = "button"; zIn.onclick = () => { zoom = Math.min(2.2, zoom + 0.2); draw(); };
    const zOut = add(bar2, "button", "−"); zOut.type = "button"; zOut.onclick = () => { zoom = Math.max(0.5, zoom - 0.2); draw(); };
    const preview3dBtn = add(bar2, "button", t("Podgląd 3D", "Auto-3D Preview"), "primary");
    preview3dBtn.id = "fp-preview-3d"; preview3dBtn.type = "button";
    preview3dBtn.onclick = () => onPreview3D?.(state);

    if (validationErrors.length) {
      add(wrap, "p", `${t("Błędy geometrii", "Geometry errors")}: ${validationErrors.join(" · ")}`, "feedback error");
    }

    const grid = add(wrap, "div", "", "fp-editor");
    const vbW = Math.round(640 / zoom), vbH = Math.round(400 / zoom);
    const svg = elSvg("svg", { viewBox: `0 0 ${vbW} ${vbH}`, class: "fp-canvas", role: "img", "aria-label": t("Płótno rzutu 2D", "2D Floor Plan canvas") });
    if (bgDataUrl) {
      svg.append(elSvg("image", { href: bgDataUrl, x: 0, y: 0, width: vbW, height: vbH, opacity: bgOpacity, preserveAspectRatio: "xMidYMid meet" }));
    }
    for (let x = 0; x <= vbW; x += PX) svg.append(elSvg("line", { x1: x, y1: 0, x2: x, y2: vbH, stroke: "var(--ehx-border)", "stroke-width": 0.6 }));
    for (let y = 0; y <= vbH; y += PX) svg.append(elSvg("line", { x1: 0, y1: y, x2: vbW, y2: y, stroke: "var(--ehx-border)", "stroke-width": 0.6 }));

    const fl = activeFloor();
    const dimensions = elSvg("g", { "pointer-events": "none" });
    for (const r of fl.rooms || []) {
      const pts = r.polygon || [];
      if (pts.length < 3) continue;
      const isSel = r.room_id === selectedId;
      const polyEl = elSvg("polygon", {
        points: pts.map(([x, y]) => `${(x * PX).toFixed(1)},${(y * PX).toFixed(1)}`).join(" "),
        fill: isSel ? "var(--ehx-selected)" : "var(--ehx-card-background)",
        stroke: isSel ? "var(--ehx-accent-primary)" : "var(--ehx-data-estimated)",
        "stroke-width": isSel ? Math.max(2.6, Number(r.wall_thickness_m || 0.24) * 10) : Math.max(1.8, Number(r.wall_thickness_m || 0.24) * 8),
        "fill-opacity": 0.85,
        style: "cursor:pointer",
      });
      polyEl.addEventListener("click", (ev) => {
        if (tool === "door" || tool === "window") return; // let svg handler place opening
        ev.stopPropagation();
        selectedId = r.room_id;
        draw();
      });
      svg.append(polyEl);

      // Metric edge lengths & openings
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i], b = pts[(i + 1) % pts.length];
        const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const mx = (a[0] + b[0]) * 0.5 * PX, my = (a[1] + b[1]) * 0.5 * PX;
        if (isSel && len >= 0.8) {
          const dim = elSvg("text", { x: mx, y: my - 4, "text-anchor": "middle", "font-size": 9,
            fill: "var(--ehx-text-secondary)", stroke: "var(--ehx-card-background)", "stroke-width": 3,
            "paint-order": "stroke", "stroke-linejoin": "round" });
          dim.textContent = `${len.toFixed(1)}m`;
          dimensions.append(dim);
        }
      }
      for (const d of r.doors || []) {
        const wi = Number(d.wall_index ?? 0) % pts.length;
        const a = pts[wi], b = pts[(wi + 1) % pts.length], len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        const tx = (b[0] - a[0]) / len, ty = (b[1] - a[1]) / len;
        const s0 = Number(d.offset_m ?? 0.4), s1 = s0 + Number(d.width_m ?? 0.9);
        svg.append(elSvg("line", {
          x1: (a[0] + tx * s0) * PX, y1: (a[1] + ty * s0) * PX,
          x2: (a[0] + tx * s1) * PX, y2: (a[1] + ty * s1) * PX,
          stroke: "var(--ehx-status-warning)", "stroke-width": 4.5,
        }));
      }
      for (const w of r.windows || []) {
        const wi = Number(w.wall_index ?? 0) % pts.length;
        const a = pts[wi], b = pts[(wi + 1) % pts.length], len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        const tx = (b[0] - a[0]) / len, ty = (b[1] - a[1]) / len;
        const s0 = Number(w.offset_m ?? 0.6), s1 = s0 + Number(w.width_m ?? 1.4);
        svg.append(elSvg("line", {
          x1: (a[0] + tx * s0) * PX, y1: (a[1] + ty * s0) * PX,
          x2: (a[0] + tx * s1) * PX, y2: (a[1] + ty * s1) * PX,
          stroke: "var(--ehx-data-forecast)", "stroke-width": 4.5,
        }));
      }

      const caption = `${r.name} (${polyArea(pts).toFixed(1)} m²)`;
      const title = elSvg("title");
      title.textContent = caption;
      polyEl.append(title);
      const symbols = [...(fl.sensors || []), ...(fl.equipment || [])].map(s => [s.x * PX, s.y * PX]);
      const anchor = roomLabelPosition(pts.map(([x, y]) => [x * PX, y * PX]), symbols, caption.length * 5.2);
      if (anchor) {
        const lbl = elSvg("text", { x: anchor.x, y: anchor.y, "text-anchor": "middle", "font-size": 10.5,
          "dominant-baseline": "central", "pointer-events": "none", fill: "var(--ehx-text-primary)", "font-weight": 650 });
        const chars = Math.floor(anchor.span / 5.2);
        lbl.textContent = chars >= caption.length ? caption : caption.slice(0, chars - 1) + "…";
        svg.append(lbl);
      }

      if (isSel) {
        pts.forEach((p, vi) => {
          const handle = elSvg("circle", { cx: p[0] * PX, cy: p[1] * PX, r: 5.5, fill: "var(--ehx-accent-primary)", stroke: "var(--ehx-card-background)", "stroke-width": 1.6, style: "cursor:move" });
          handle.addEventListener("pointerdown", (ev) => {
            ev.stopPropagation();
            pushUndo();
            dragVertex = { roomId: r.room_id, vIdx: vi };
            svg.setPointerCapture?.(ev.pointerId);
          });
          svg.append(handle);
        });
      }
    }

    svg.append(dimensions);
    // Active polygon sketch
    if (draftPoly.length) {
      svg.append(elSvg("polyline", {
        points: draftPoly.map(([x, y]) => `${x * PX},${y * PX}`).join(" "),
        fill: "none", stroke: "var(--ehx-accent-primary)", "stroke-width": 2, "stroke-dasharray": "4 3",
      }));
      for (const [x, y] of draftPoly) svg.append(elSvg("circle", { cx: x * PX, cy: y * PX, r: 4, fill: "var(--ehx-accent-primary)" }));
    }

    for (const eq of fl.equipment || []) {
      svg.append(elSvg("circle", { cx: eq.x * PX, cy: eq.y * PX, r: 8, fill: "var(--ehx-data-forecast)", stroke: "var(--ehx-card-background)", "stroke-width": 2 }));
    }
    for (const sn of fl.sensors || []) {
      svg.append(elSvg("rect", { x: sn.x * PX - 5, y: sn.y * PX - 5, width: 10, height: 10, rx: 2, fill: "var(--ehx-status-success)", stroke: "var(--ehx-card-background)", "stroke-width": 1.5 }));
    }

    svg.addEventListener("pointermove", (ev) => {
      if (!dragVertex) return;
      const rm = findRoom(dragVertex.roomId);
      if (!rm) return;
      const rect = svg.getBoundingClientRect();
      const [xm, ym] = snapPt(((ev.clientX - rect.left) / rect.width) * vbW / PX, ((ev.clientY - rect.top) / rect.height) * vbH / PX);
      rm.polygon[dragVertex.vIdx] = [xm, ym];
      onPlanChange?.(state);
      draw();
    });
    svg.addEventListener("pointerup", () => { dragVertex = null; });

    svg.addEventListener("click", (ev) => {
      const rect = svg.getBoundingClientRect();
      const rawX = ((ev.clientX - rect.left) / rect.width) * vbW / PX;
      const rawY = ((ev.clientY - rect.top) / rect.height) * vbH / PX;
      const refPt = draftPoly.length ? draftPoly[draftPoly.length - 1] : null;
      const [xm, ym] = snapPt(rawX, rawY, refPt);
      if (tool === "polygon") {
        if (draftPoly.length >= 3 && Math.hypot(xm - draftPoly[0][0], ym - draftPoly[0][1]) < 0.7) { finishPolygon(); return; }
        draftPoly.push([xm, ym]); draw(); return;
      }
      if (tool === "rect") {
        pushUndo();
        fl.rooms = fl.rooms || [];
        const n = fl.rooms.length + 1, rid = `room_${fl.floor_id}_${n}`;
        fl.rooms.push({ room_id: rid, name: `${t("Pokój", "Room")} ${n}`, wall_thickness_m: 0.24, ceiling_height_m: fl.ceiling_height_m || 2.7, thermal_zone: "zone_default", polygon: [[xm, ym], [xm + 4, ym], [xm + 4, ym + 3.5], [xm, ym + 3.5]], doors: [], windows: [], entity_bindings: {} });
        selectedId = rid; onPlanChange?.(state); draw(); return;
      }
      if (tool === "door" || tool === "window") {
        const rm = findRoom(selectedId) || fl.rooms?.[0];
        if (!rm) { notice = t("Najpierw utwórz lub wybierz pokój.", "Create or select a room first."); draw(); return; }
        pushUndo();
        const nw = nearestWall(rm, rawX, rawY);
        const key = tool === "door" ? "doors" : "windows";
        rm[key] = rm[key] || [];
        const w = tool === "door" ? 0.9 : 1.4;
        rm[key].push({ wall_index: nw.wall_index, offset_m: Number(Math.max(0.1, Math.min(nw.len - w - 0.1, nw.offset_m - w * 0.5)).toFixed(2)), width_m: w, height_m: tool === "door" ? 2.05 : 1.3, sill_m: tool === "door" ? 0 : 0.9 });
        selectedId = rm.room_id; notice = `${t("Dodano", "Added")} ${tool}`; onPlanChange?.(state); draw(); return;
      }
      if (tool === "equipment") {
        pushUndo(); fl.equipment = fl.equipment || [];
        const id = `eq_${fl.floor_id}_${fl.equipment.length + 1}`;
        fl.equipment.push({ id, name: `${t("Urządzenie", "Equipment")} ${fl.equipment.length + 1}`, category: "heat_pump_hvac", x: xm, y: ym, entity_bindings: {} });
        selectedId = id; onPlanChange?.(state); draw(); return;
      }
      if (tool === "sensor") {
        pushUndo(); fl.sensors = fl.sensors || [];
        fl.sensors.push({ id: `sn_${fl.floor_id}_${fl.sensors.length + 1}`, name: "Sensor", x: xm, y: ym, entity_id: "" });
        onPlanChange?.(state); draw(); return;
      }
      if (tool === "scale") {
        scalePts.push([rawX * PX, rawY * PX]);
        if (scalePts.length === 2) {
          const pxDist = Math.hypot(scalePts[1][0] - scalePts[0][0], scalePts[1][1] - scalePts[0][1]);
          if (pxDist > 5) {
            state.scale_m_per_px = Number((4.0 / pxDist).toFixed(5));
            notice = t(`Skala skalibrowana (odcinek referencyjny 4 m): ${state.scale_m_per_px} m/px`, `Scale calibrated (4 m ref): ${state.scale_m_per_px} m/px`);
          }
          scalePts = []; tool = "select";
        } else notice = t("Kliknij drugi punkt odcinka 4 m.", "Click the second endpoint for 4 m calibration.");
        draw(); return;
      }
      selectedId = null; draw();
    });
    grid.append(svg);

    // Contextual Property Inspector
    const insp = add(grid, "div", "", "ehx-kpi-card");
    add(insp, "strong", t("Inspektor właściwości", "Property Inspector"));
    const totalArea = (fl.rooms || []).reduce((a, r) => a + polyArea(r.polygon), 0);
    add(insp, "small", `${t("Powierzchnia piętra", "Floor area")}: ${totalArea.toFixed(2)} m² · ${(totalArea * (fl.ceiling_height_m || 2.7)).toFixed(2)} m³`, "muted");

    const flNameIn = add(add(insp, "label", t("Nazwa piętra", "Floor name")), "input");
    flNameIn.type = "text"; flNameIn.value = fl.name || fl.floor_id;
    flNameIn.onchange = () => { fl.name = flNameIn.value; onPlanChange?.(state); draw(); };
    const ceilIn = add(add(insp, "label", t("Wysokość sufitu (m)", "Ceiling height (m)")), "input");
    ceilIn.type = "number"; ceilIn.step = "0.1"; ceilIn.value = fl.ceiling_height_m || 2.7;
    ceilIn.onchange = () => { fl.ceiling_height_m = Number(ceilIn.value); onPlanChange?.(state); draw(); };
    const roofSel = add(add(insp, "label", t("Typ dachu", "Roof type")), "select");
    for (const rt of ["gable", "hip", "flat", "none"]) roofSel.add(new Option(rt, rt));
    roofSel.value = state.roof?.type || "gable";
    roofSel.onchange = () => { state.roof = { ...(state.roof || {}), type: roofSel.value }; onPlanChange?.(state); };

    const selRoom = findRoom(selectedId);
    if (selRoom) {
      add(insp, "small", `${t("Wybrano pokój", "Selected room")}: ${selRoom.name}`, "muted");
      const rName = add(add(insp, "label", t("Nazwa pokoju", "Room name")), "input");
      rName.type = "text"; rName.value = selRoom.name;
      rName.onchange = () => { selRoom.name = rName.value; onPlanChange?.(state); draw(); };
      const wtIn = add(add(insp, "label", t("Grubość ściany (m)", "Wall thickness (m)")), "input");
      wtIn.type = "number"; wtIn.step = "0.02"; wtIn.min = "0.05"; wtIn.max = "1.2"; wtIn.value = selRoom.wall_thickness_m ?? 0.24;
      wtIn.onchange = () => { selRoom.wall_thickness_m = Number(wtIn.value); onPlanChange?.(state); draw(); };
      const tzIn = add(add(insp, "label", t("Strefa cieplna", "Thermal zone")), "input");
      tzIn.type = "text"; tzIn.value = selRoom.thermal_zone || "";
      tzIn.onchange = () => { selRoom.thermal_zone = tzIn.value; onPlanChange?.(state); };
      const matIn = add(add(insp, "label", t("Materiał / izolacja", "Material / insulation")), "input");
      matIn.type = "text"; matIn.value = selRoom.material || "";
      matIn.onchange = () => { selRoom.material = matIn.value; onPlanChange?.(state); };

      // Inline HA entity binding picker
      const eSel = add(add(insp, "label", t("Czujnik temperatury (HA)", "Temp sensor (HA)")), "select");
      eSel.add(new Option(t("— brak —", "— none —"), ""));
      for (const eid of discoveredEntities) eSel.add(new Option(eid, eid));
      eSel.value = selRoom.entity_bindings?.temperature || "";
      eSel.onchange = () => { selRoom.entity_bindings = { ...(selRoom.entity_bindings || {}), temperature: eSel.value }; onPlanChange?.(state); };

      const rmBtns = add(insp, "div", "", "ehx-chip-row");
      const splitBtn = add(rmBtns, "button", t("Podziel", "Split")); splitBtn.type = "button";
      splitBtn.onclick = () => {
        const xs = selRoom.polygon.map((p) => p[0]), ys = selRoom.polygon.map((p) => p[1]);
        const midX = Number(((Math.min(...xs) + Math.max(...xs)) * 0.5).toFixed(2));
        const y0 = Math.min(...ys), y1 = Math.max(...ys), x0 = Math.min(...xs), x1 = Math.max(...xs);
        if (x1 - x0 < 1.5) return;
        pushUndo();
        selRoom.polygon = [[x0, y0], [midX, y0], [midX, y1], [x0, y1]];
        const rid = `room_${fl.floor_id}_${fl.rooms.length + 1}`;
        fl.rooms.push({ ...JSON.parse(JSON.stringify(selRoom)), room_id: rid, name: `${selRoom.name} B`, polygon: [[midX, y0], [x1, y0], [x1, y1], [midX, y1]], doors: [], windows: [] });
        onPlanChange?.(state); draw();
      };
      const addVBtn = add(rmBtns, "button", t("+ Wierzch.", "+ Vertex")); addVBtn.type = "button";
      addVBtn.onclick = () => {
        pushUndo();
        const a = selRoom.polygon[0], b = selRoom.polygon[1];
        selRoom.polygon.splice(1, 0, [Number(((a[0] + b[0]) * 0.5).toFixed(2)), Number(((a[1] + b[1]) * 0.5).toFixed(2))]);
        onPlanChange?.(state); draw();
      };
      const delVBtn = add(rmBtns, "button", t("− Wierzch.", "− Vertex")); delVBtn.type = "button"; delVBtn.disabled = selRoom.polygon.length <= 3;
      delVBtn.onclick = () => { if (selRoom.polygon.length <= 3) return; pushUndo(); selRoom.polygon.pop(); onPlanChange?.(state); draw(); };
    }

    const saveDraftBtn = add(insp, "button", t("Zapisz szkic (draft)", "Save Draft"), "primary");
    saveDraftBtn.type = "button";
    saveDraftBtn.onclick = async () => {
      try {
        const res = await call("building/floor_plan", { payload: { op: "save_draft", plan: state } });
        validationErrors = res?.validation?.errors || [];
        if (!signal?.aborted) {
          notice = res?.validation?.valid ? t(`Zapisano szkic: ${res.total_area_m2} m²`, `Draft saved: ${res.total_area_m2} m²`) : t("Popraw błędy walidacji.", "Fix validation errors.");
          draw();
        }
      } catch { if (!signal?.aborted) { notice = t("Nie udało się zapisać szkicu.", "Failed to save draft."); draw(); } }
    };
    const publishBtn = add(insp, "button", t("Opublikuj rzut", "Publish"));
    publishBtn.id = "fp-publish-btn"; publishBtn.type = "button";
    publishBtn.onclick = async () => {
      try {
        const res = await call("building/floor_plan", { payload: { op: "publish", plan: state } });
        validationErrors = res?.validation?.errors || [];
        if (!signal?.aborted) {
          notice = res?.validation?.valid === false ? t("Nie można opublikować z błędami.", "Cannot publish with errors.") : t(`Opublikowano: ${res?.total_area_m2 ?? totalArea.toFixed(1)} m²`, `Published: ${res?.total_area_m2 ?? totalArea.toFixed(1)} m²`);
          draw();
        }
      } catch { if (!signal?.aborted) { notice = t("Błąd publikacji.", "Publish failed."); draw(); } }
    };
    const rbBtn = add(insp, "button", t("Cofnij wersję", "Rollback")); rbBtn.type = "button";
    rbBtn.onclick = async () => {
      try {
        const res = await call("building/floor_plan", { payload: { op: "rollback" } });
        if (res?.plan) state = res.plan;
        notice = t("Przywrócono poprzednią rewizję.", "Rolled back to previous revision.");
      } catch { notice = t("Brak wcześniejszej rewizji.", "No previous revision."); }
      if (!signal?.aborted) draw();
    };
    const ioRow = add(insp, "div", "", "ehx-chip-row");
    const expBtn = add(ioRow, "button", t("Eksport JSON", "Export JSON")); expBtn.type = "button";
    expBtn.onclick = () => {
      const payload = JSON.stringify(state, null, 2);
      const url = URL.createObjectURL(new Blob([payload], { type: "application/json" }));
      const a = document.createElement("a"); a.href = url; a.download = "effihavex-floor-plan.json";
      document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
      notice = t(`Pobrano (${payload.length} B)`, `Downloaded (${payload.length} B)`); draw();
    };
    const impIn = add(add(insp, "label", t("Import JSON rzutu", "Import plan JSON")), "input");
    impIn.type = "file"; impIn.accept = ".json";
    impIn.onchange = async () => {
      const f = impIn.files?.[0]; if (!f) return;
      try { pushUndo(); state = JSON.parse(await f.text()); floorIdx = 0; notice = t("Zaimportowano JSON.", "Imported JSON."); }
      catch { notice = t("Nieprawidłowy plik JSON.", "Invalid JSON file."); }
      draw();
    };
    const bgIn = add(add(insp, "label", t("Obraz podkładu (lokalny)", "Background plan image (local)")), "input");
    bgIn.type = "file"; bgIn.accept = "image/*";
    bgIn.onchange = () => {
      const f = bgIn.files?.[0]; if (!f) return;
      const fr = new FileReader(); fr.onload = () => { bgDataUrl = String(fr.result || ""); draw(); };
      fr.readAsDataURL(f);
    };
    if (notice) add(insp, "small", notice, "muted");
  }
  draw();
}
