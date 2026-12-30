// Unified Digital Twin Hub (Alpha.9, Package B): Real WebGL2 PBR 3D | 2D Floor Plan | Room Intel | Graph
import { createTwin3DRenderer } from "./twin-3d-engine.js";
import { parseGlbScene } from "./twin-glb-loader.js";
import { mountFloorPlanStudio } from "./floor-plan-studio.js";
import { mountRoomIntelligence } from "./room-intelligence.js";
import { mount as mountRelationships } from "./relationships.js";

const OVERLAY_OPTIONS = [
  ["none", "Nakładka: brak", "Overlay: none"],
  ["temperature", "Temperatura", "Temperature"],
  ["humidity", "Wilgotność", "Humidity"],
  ["co2", "CO₂", "CO₂"],
  ["iaq", "Jakość powietrza (IAQ)", "Air quality (IAQ)"],
  ["occupancy", "Obecność", "Occupancy"],
  ["lighting", "Oświetlenie", "Lighting"],
  ["electrical_flow", "Przepływ elektryczny", "Electrical flow"],
  ["thermal_flow", "Przepływ ciepła", "Thermal flow"],
  ["water_flow", "Przepływ wody", "Water flow"],
  ["ventilation", "Wentylacja", "Ventilation"],
  ["alarms", "Aktywne alarmy", "Active alarms"],
  ["ai_decisions", "Decyzje AI", "AI decisions"],
  ["forecasts", "Prognozy", "Forecasts"],
];

export async function mount({ root, call, signal, lang, view, uiMode }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let activeTab = "3d";
  let floorPlan = null;
  let scene3d = null;
  let glbScene = null;
  let renderer = null;
  let overlay = "none";
  let visibleFloor = "all";
  let exploded = 0;
  let cameraType = "perspective";
  let showRoof = true;
  let transparentWalls = false;
  let sectionY = 12;
  let modelScale = 1.0;
  let modelYaw = 0.0;
  let selectedObj = null;
  let glbStatus = "";
  let bindNotice = "";
  let force2d = false;
  let discoveredEntities = [];
  let revision = "";
  let canRollback = false;
  let pendingData = null;
  let objects = {};
  const modelCall = (payload) => call("glb", { payload });
  async function restore(result) {
    const asset = result?.asset;
    let scene = null;
    if (asset) {
      const bytes = Uint8Array.from(atob(asset.data), c => c.charCodeAt(0));
      scene = await parseGlbScene(bytes.buffer);
      for (const mesh of scene.meshes) Object.assign(mesh, asset.objects[mesh.object_id] || {});
    }
    if (signal?.aborted) return;
    revision = result?.revision || "";
    canRollback = !!result?.rollback;
    objects = asset?.objects || {};
    modelScale = asset?.scale ?? 1;
    modelYaw = asset?.yaw ?? 0;
    visibleFloor = "all";
    selectedObj = pendingData = null;
    glbScene = scene;
    glbStatus = asset ? t("Wczytano lokalny GLB", "Loaded local GLB") : "";
  }
  async function saveModel(nextObjects = objects) {
    if (!glbScene || pendingData === false || (!pendingData && !revision)) throw new Error("preview");
    const result = await modelCall({
      op: "save", revision, scale: modelScale, yaw: modelYaw, objects: nextObjects,
      ...(pendingData ? { data: pendingData } : {}),
    });
    revision = result.revision;
    canRollback = result.rollback;
    objects = nextObjects;
    pendingData = null;
    for (const mesh of glbScene.meshes) Object.assign(mesh, objects[mesh.object_id] || {});
    glbStatus = t("Zapisano GLB w HA", "GLB saved in HA");
  }

  try {
    const res = await call("building/floor_plan", { payload: { op: "get" } });
    floorPlan = res?.plan || null;
    scene3d = res?.scene_3d || null;
    if (res?.prefs_3d) {
      cameraType = res.prefs_3d.camera_type || cameraType;
      showRoof = res.prefs_3d.show_roof ?? showRoof;
      transparentWalls = res.prefs_3d.transparent_walls ?? transparentWalls;
      overlay = res.prefs_3d.overlay || overlay;
    }
  } catch { floorPlan = null; }
  try {
    const disc = await call("building/discover");
    for (const c of disc?.candidates || []) {
      for (const e of Object.values(c.entities || {})) if (e && !discoveredEntities.includes(e)) discoveredEntities.push(e);
    }
  } catch { /* Discovery optional */ }
  try { await restore(await modelCall({ op: "get" })); }
  catch { glbStatus = t("Nie udało się odczytać GLB. Dostępny jest plan 2D.", "GLB unavailable. The 2D plan is available."); }
  if (signal?.aborted) return;

  const dispose3d = () => { if (renderer) { renderer.dispose(); renderer = null; } };
  signal?.addEventListener("abort", dispose3d, { once: true });

  async function draw() {
    dispose3d();
    if (signal?.aborted) return;
    root.replaceChildren();
    const nav = add(root, "div", "", "ehx-chip-row");
    for (const [id, pl, en] of [
      ["3d", "Cyfrowy bliźniak 3D (WebGL2)", "3D Digital Twin (WebGL2)"],
      ["2d", "Studio rzutu 2D", "Floor Plan Studio (2D)"],
      ["room", "Inteligencja pokoju", "Room Intelligence"],
      ["graph", "Graf relacji", "Relationship Graph"],
    ]) {
      const b = add(nav, "button", t(pl, en), activeTab === id ? "primary" : "");
      b.type = "button";
      b.onclick = () => { activeTab = id; draw(); };
    }

    const body = add(root, "div", "", "body");
    if (activeTab === "3d") {
      const card = add(body, "section", "", "card compact");
      const hRow = add(card, "div", "", "section-head");
      add(hRow, "h2", t("Interaktywny cyfrowy bliźniak 3D", "Interactive 3D Digital Twin"));
      add(hRow, "span", glbScene
        ? t("Siatki trójkątne GLB v2 + PBR", "GLB v2 triangle meshes + PBR")
        : t("Ekstruzja wklęsłych wielokątów + otwory", "Concave polygon extrusion + openings"), "ehx-badge");

      const bar = add(card, "div", "", "fp-toolbar");
      for (const [id, lbl] of [["iso-nw", "ISO NW"], ["iso-ne", "ISO NE"], ["south", t("Południe", "South")], ["top", t("Góra", "Top")], ["reset", t("Reset", "Reset")]]) {
        const b = add(bar, "button", lbl); b.type = "button"; b.onclick = () => renderer?.setPreset(id);
      }
      const camBtn = add(bar, "button", cameraType === "perspective" ? t("Ortograficzna", "Ortho") : t("Perspektywa", "Perspective"));
      camBtn.id = "twin-cam-toggle"; camBtn.type = "button";
      camBtn.onclick = () => {
        cameraType = cameraType === "perspective" ? "orthographic" : "perspective";
        renderer?.setCameraType(cameraType);
        camBtn.textContent = cameraType === "perspective" ? t("Ortograficzna", "Ortho") : t("Perspektywa", "Perspective");
      };
      const fsBtn = add(bar, "button", t("Pełny ekran", "Fullscreen"));
      fsBtn.type = "button";
      fsBtn.onclick = () => {
        const w = card.querySelector(".twin-canvas-wrap");
        if (w?.requestFullscreen) w.requestFullscreen().catch(() => {});
      };
      const mode2dBtn = add(bar, "button", force2d ? t("Tryb WebGL2", "Use WebGL2") : t("Podgląd 2D", "2D Fallback"));
      mode2dBtn.id = "twin-mode-toggle"; mode2dBtn.type = "button";
      mode2dBtn.onclick = () => { force2d = !force2d; draw(); };

      const activeScene = glbScene || (scene3d?.meshes?.length ? scene3d : {
        meshes: [
          { object_id: "zone_1", name: t("Strefa główna (schemat)", "Main Zone (schematic)"), kind: "room", floor_index: 0, elevation_m: 0, ceiling_height_m: 2.8, wall_thickness_m: 0.24, polygon: [[0, 0], [6, 0], [6, 3.2], [3.5, 3.2], [3.5, 5], [0, 5]], doors: [{ wall_index: 0, offset_m: 1.0, width_m: 0.9, height_m: 2.05 }], windows: [{ wall_index: 1, offset_m: 0.8, width_m: 1.6, height_m: 1.3, sill_m: 0.9 }], entity_bindings: {} },
          { object_id: "hp_1", name: "HVAC", kind: "heat_pump_hvac", floor_index: 0, box: { x: -1.3, y: 0.65, z: 2.0, w: 1.0, h: 1.3, d: 0.8 }, entity_bindings: {} },
          { object_id: "bat_1", name: t("Magazyn", "Battery"), kind: "battery_storage", floor_index: 0, box: { x: 7.4, y: 0.75, z: 1.6, w: 0.85, h: 1.5, d: 0.5 }, entity_bindings: {} },
        ],
        roof: { type: "gable", pitch_deg: 24 },
        topology_flows: [],
        bounds: { min: [-2, 0, 0], max: [8, 2.8, 5] },
      });

      const ctrlRow = add(card, "div", "", "fp-toolbar");
      const floorIndices = [...new Set((activeScene.meshes || []).map((m) => Number(m.floor_index || 0)))].sort((a, b) => a - b);
      const flSel = add(ctrlRow, "select");
      flSel.id = "twin-floor-filter";
      flSel.add(new Option(t("Wszystkie piętra", "All floors"), "all"));
      for (const fi of floorIndices) flSel.add(new Option(floorPlan?.floors?.[fi]?.name || `${t("Piętro", "Floor")} ${fi}`, String(fi)));
      flSel.value = visibleFloor;
      flSel.onchange = () => { visibleFloor = flSel.value; renderer?.setVisibleFloor(visibleFloor); };

      const ovSel = add(ctrlRow, "select");
      ovSel.id = "twin-overlay-select";
      for (const [val, pl, en] of OVERLAY_OPTIONS) ovSel.add(new Option(t(pl, en), val));
      ovSel.value = overlay;
      ovSel.onchange = () => { overlay = ovSel.value; renderer?.setOverlay(overlay); };

      const roofLbl = add(ctrlRow, "label", "", "toggle");
      const roofChk = add(roofLbl, "input"); roofChk.id = "twin-roof-chk"; roofChk.type = "checkbox"; roofChk.checked = showRoof;
      roofChk.onchange = () => { showRoof = roofChk.checked; renderer?.setShowRoof(showRoof); };
      add(roofLbl, "span", t("Dach", "Roof"));

      const wallLbl = add(ctrlRow, "label", "", "toggle");
      const wallChk = add(wallLbl, "input"); wallChk.id = "twin-wall-alpha"; wallChk.type = "checkbox"; wallChk.checked = transparentWalls;
      wallChk.onchange = () => { transparentWalls = wallChk.checked; renderer?.setTransparentWalls(transparentWalls); };
      add(wallLbl, "span", t("Przezroczyste ściany", "Transparent walls"));

      const expLbl = add(ctrlRow, "label", "", "toggle");
      const expIn = add(expLbl, "input"); expIn.id = "twin-exploded-range"; expIn.type = "range"; expIn.min = 0; expIn.max = 2; expIn.step = 0.25; expIn.value = exploded;
      expIn.oninput = () => { exploded = Number(expIn.value); renderer?.setExploded(exploded); };
      add(expLbl, "span", t("Rozstrzał", "Exploded"));

      const secLbl = add(ctrlRow, "label", "", "toggle");
      const secIn = add(secLbl, "input"); secIn.id = "twin-section-y"; secIn.type = "range"; secIn.min = 0.5; secIn.max = 12; secIn.step = 0.25; secIn.value = sectionY;
      secIn.oninput = () => { sectionY = Number(secIn.value); renderer?.setSectionY(sectionY); };
      add(secLbl, "span", t("Przekrój Y", "Section Y"));

      const split = add(card, "div", "", "fp-editor");
      const wrap = add(split, "div", "", "twin-canvas-wrap");
      const canvas = add(wrap, "canvas", "", "twin-canvas");
      const labels = add(wrap, "div");

      const insp = add(split, "div", "", "ehx-kpi-card");
      add(insp, "strong", t("Inspektor obiektu i encji", "Object & Entity Inspector"));
      const selInfo = add(insp, "small", selectedObj ? `${selectedObj.name} (${selectedObj.kind})` : t("Kliknij bryłę lub etykietę w 3D.", "Click a 3D mesh or label."), "muted");
      selInfo.id = "twin-sel-info";

      const roleSel = add(insp, "select");
      for (const r of ["temperature", "humidity", "co2", "occupancy", "power_w", "lighting_pct"]) roleSel.add(new Option(r, r));
      const eidIn = add(insp, "input");
      eidIn.type = "text"; eidIn.placeholder = "sensor.room_temperature";
      if (selectedObj?.entity_bindings?.temperature) eidIn.value = selectedObj.entity_bindings.temperature;
      roleSel.onchange = () => { eidIn.value = selectedObj?.entity_bindings?.[roleSel.value] || ""; };
      const floorIn = glbScene ? add(insp, "input") : null;
      if (floorIn) {
        floorIn.type = "number"; floorIn.min = 0; floorIn.max = 255;
        floorIn.value = selectedObj?.floor_index || 0;
        floorIn.setAttribute("aria-label", t("Numer piętra", "Floor index"));
        add(insp, "small", t("Numer piętra od 0. Zapis razem z powiązaniem.", "Floor index from 0. Saved with the binding."));
      }
      const bindBtn = add(insp, "button", t("Powiąż encję", "Bind entity"), "primary");
      bindBtn.type = "button";
      bindBtn.disabled = !selectedObj || (glbScene && pendingData !== null);
      bindBtn.onclick = async () => {
        if (!selectedObj || !eidIn.value.trim()) return;
        try {
          if (glbScene) {
            const id = selectedObj.object_id;
            await saveModel({ ...objects, [id]: {
              floor_index: Number(floorIn.value),
              entity_bindings: { ...objects[id]?.entity_bindings, [roleSel.value]: eidIn.value.trim() },
            } });
          } else {
            await call("building/floor_plan", { payload: { op: "bind_object", object_id: selectedObj.object_id, role: roleSel.value, entity_id: eidIn.value.trim() } });
          }
          bindNotice = t(`Powiązano ${selectedObj.object_id} → ${eidIn.value.trim()}`, `Bound ${selectedObj.object_id} → ${eidIn.value.trim()}`);
        } catch {
          bindNotice = t("Nie udało się zapisać powiązania.", "Failed to save entity binding.");
        }
        if (!signal?.aborted) draw();
      };
      const savePrefsBtn = add(insp, "button", t("Zapisz widok 3D", "Save 3D prefs"));
      savePrefsBtn.type = "button";
      savePrefsBtn.onclick = async () => {
        try {
          await call("building/floor_plan", { payload: { op: "save_3d_prefs", prefs: { camera_type: cameraType, show_roof: showRoof, transparent_walls: transparentWalls, overlay } } });
          bindNotice = t("Zapisano preferencje widoku 3D.", "Saved 3D view preferences.");
        } catch { bindNotice = t("Błąd zapisu preferencji.", "Could not save preferences."); }
        if (!signal?.aborted) draw();
      };
      if (bindNotice) add(insp, "small", bindNotice, "muted");

      renderer = createTwin3DRenderer(canvas, {
        force2d,
        labelLayer: labels,
        onSelect: (m) => {
          selectedObj = m;
          roleSel.onchange();
          if (floorIn) floorIn.value = m.floor_index || 0;
          const st = card.querySelector("#twin-sel-info");
          if (st) st.textContent = `${m.name || m.object_id} (${m.kind})`;
          bindBtn.disabled = !!glbScene && pendingData !== null;
        },
      });
      renderer.setScene(activeScene);
      renderer.setVisibleFloor(visibleFloor);
      renderer.setOverlay(overlay);
      renderer.setExploded(exploded);
      renderer.setCameraType(cameraType);
      renderer.setShowRoof(showRoof);
      renderer.setTransparentWalls(transparentWalls);
      renderer.setSectionY(sectionY);
      renderer.setModelTransform(modelScale, modelYaw);

      const meta = add(card, "p", `${t("Silnik renderowania", "Renderer")}: ${renderer.mode} · ${glbStatus || t("Geometria z rzutu 2D / schemat wklęsły (bez zewnętrznego GLB)", "2D floor plan / concave schematic (no external GLB)")}`, "muted");
      meta.id = "twin-mode-info";

      if (uiMode !== "basic") {
        const upBar = add(card, "div", "", "fp-toolbar ehx-expert-only");
        upBar.classList.add("twin-file-tools");
        card.insertBefore(upBar, split);
        const up = add(upBar, "input");
        up.id = "twin-glb-upload";
        up.type = "file"; up.accept = ".glb,.gltf";
        up.onchange = async () => {
          const file = up.files?.[0];
          if (!file) return;
          if (file.size > 16 * 1024 * 1024) { glbStatus = t("Plik za duży (>16 MB).", "File too large (>16 MB)."); draw(); return; }
          try {
            const buffer = await file.arrayBuffer();
            const parsed = await parseGlbScene(buffer);
            if (signal?.aborted) return;
            const binary = new Uint8Array(buffer);
            pendingData = null;
            if (file.size <= 2 * 1024 * 1024 && String.fromCharCode(...binary.subarray(0, 4)) === "glTF") {
              let data = "";
              for (let i = 0; i < binary.length; i += 8192) data += String.fromCharCode(...binary.subarray(i, i + 8192));
              pendingData = btoa(data);
            } else {
              pendingData = false;
            }
            objects = {};
            selectedObj = null;
            visibleFloor = "all";
            glbScene = parsed;
            glbStatus = t(
              `Załadowano GLB v2: ${parsed.meshCount} siatek, ${parsed.triangleCount} trójkątów, ${parsed.materialCount} materiałów, ${parsed.textureCount} tekstur`,
              `Loaded GLB v2: ${parsed.meshCount} meshes, ${parsed.triangleCount} triangles, ${parsed.materialCount} materials, ${parsed.textureCount} textures`,
            );
            glbStatus += pendingData ? t(" · podgląd, zapisz w HA", " · preview, save in HA")
              : t(" · tylko podgląd. Zapis wymaga GLB do 2 MiB.", " · preview only. Save requires GLB up to 2 MiB.");
            draw();
          } catch (err) {
            glbStatus = String(err.message || err);
            draw();
          }
        };
        const scLbl = add(upBar, "label", "", "toggle");
        add(scLbl, "span", t("Skala", "Scale"));
        const scIn = add(scLbl, "input"); scIn.type = "number"; scIn.step = "0.1"; scIn.min = "0.1"; scIn.max = "10"; scIn.value = String(modelScale);
        scIn.onchange = () => { modelScale = Number(scIn.value) || 1; renderer?.setModelTransform(modelScale, modelYaw); };
        const rotLbl = add(upBar, "label", "", "toggle");
        add(rotLbl, "span", t("Obrót°", "Yaw°"));
        const rotIn = add(rotLbl, "input"); rotIn.type = "number"; rotIn.step = "15"; rotIn.value = String(modelYaw);
        rotIn.onchange = () => { modelYaw = Number(rotIn.value) || 0; renderer?.setModelTransform(modelScale, modelYaw); };
        for (const [op, label, enabled] of [
          ["save", t("Zapisz GLB", "Save GLB"), glbScene && pendingData !== false],
          ["rollback", t("Cofnij GLB", "Roll back GLB"), canRollback],
          ["delete", t("Usuń GLB", "Delete GLB"), revision],
        ]) {
          if (!enabled) continue;
          const button = add(upBar, "button", label);
          button.id = "twin-glb-" + op;
          button.type = "button";
          button.onclick = async () => {
            if (op === "delete" && !window.confirm(t("Usunąć obie wersje GLB?", "Delete both GLB versions?"))) return;
            button.disabled = true;
            try {
              if (op === "save") await saveModel();
              else await restore(await modelCall({ op, revision, confirm: true }));
            } catch {
              glbStatus = t("Nie zapisano. Sprawdź model, limit 2 MiB i odśwież widok.", "Not saved. Check the model, 2 MiB limit and refresh.");
            }
            if (!signal?.aborted) draw();
          };
        }
      }
    } else if (activeTab === "2d") {
      mountFloorPlanStudio({
        root: body, call, signal, lang, plan: floorPlan, discoveredEntities,
        onPlanChange: (p) => { floorPlan = p; },
        onPreview3D: async (p) => {
          floorPlan = p;
          glbScene = null;
          try {
            const res = await call("building/floor_plan", { payload: { op: "extrude_3d", plan: p } });
            if (res?.scene_3d) scene3d = res.scene_3d;
          } catch { /* Fallback */ }
          activeTab = "3d";
          draw();
        },
      });
    } else if (activeTab === "room") {
      await mountRoomIntelligence({ root: body, call, signal, lang, roomId: floorPlan?.floors?.[0]?.rooms?.[0]?.room_id || "room_salon" });
    } else {
      await mountRelationships({ root: body, call, signal, lang, view });
    }
  }
  await draw();
}
