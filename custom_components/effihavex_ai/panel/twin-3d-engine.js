// Locally bundled WebGL2/WebGL1 PBR Triangle-Mesh 3D Digital Twin Engine (Alpha.9).
// Supports: real GLB triangle meshes & PBR textures, ear-clipped concave polygon extrusion,
// geometric door/window cutouts, roof visibility, section cut plane, transparent walls,
// Perspective & Orthographic cameras, Möller–Trumbore raycast picking, 13 overlays,
// animated topology flow lines, adaptive DPR, visibility suspension, and 2D fallback.
import { buildArchitecturalMeshes } from "./twin-geometry-mesh.js";

const OVERLAY_COLORS = {
  room: [0.80, 0.76, 0.69, 0.90],
  selected: [0.12, 0.18, 0.36, 0.96],
  heat_pump_hvac: [0.05, 0.58, 0.53, 0.96],
  pv_inverter: [0.85, 0.47, 0.02, 0.96],
  battery_storage: [0.08, 0.50, 0.24, 0.96],
  ev_charger: [0.12, 0.18, 0.36, 0.96],
  water_meter: [0.05, 0.58, 0.53, 0.96],
  gas_meter: [0.76, 0.42, 0.10, 0.96],
  comfort_room: [0.22, 0.55, 0.42, 0.96],
  alarm: [0.82, 0.11, 0.24, 0.96],
  cool: [0.15, 0.45, 0.82, 0.88],
  warm: [0.85, 0.47, 0.02, 0.88],
  hot: [0.82, 0.11, 0.24, 0.90],
  occupied: [0.18, 0.56, 0.35, 0.90],
  lit: [0.95, 0.72, 0.18, 0.90],
  unavailable: [0.64, 0.66, 0.70, 0.70],
  elecFlow: [0.90, 0.58, 0.05, 1.0],
  thermFlow: [0.84, 0.22, 0.20, 1.0],
  waterFlow: [0.05, 0.58, 0.70, 1.0],
};

function mat4Perspective(fov, aspect, near, far) {
  const f = 1 / Math.tan(fov / 2), nf = 1 / (near - far);
  return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
}
function mat4Ortho(l, r, b, t, n, f) {
  return new Float32Array([2 / (r - l), 0, 0, 0, 0, 2 / (t - b), 0, 0, 0, 0, -2 / (f - n), 0, -(r + l) / (r - l), -(t + b) / (t - b), -(f + n) / (f - n), 1]);
}
function mat4Mul(a, b) {
  const o = new Float32Array(16);
  for (let i = 0; i < 4; i++) {
    for (let j = 0; j < 4; j++) {
      o[i * 4 + j] = a[j] * b[i * 4] + a[4 + j] * b[i * 4 + 1] + a[8 + j] * b[i * 4 + 2] + a[12 + j] * b[i * 4 + 3];
    }
  }
  return o;
}
function mat4Translate(x, y, z) { return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]); }
function mat4RotateX(r) { const c = Math.cos(r), s = Math.sin(r); return new Float32Array([1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]); }
function mat4RotateY(r) { const c = Math.cos(r), s = Math.sin(r); return new Float32Array([c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]); }

function mat4Invert(m) {
  const inv = new Float32Array(16);
  inv[0] = m[5]*m[10]*m[15] - m[5]*m[11]*m[14] - m[9]*m[6]*m[15] + m[9]*m[7]*m[14] + m[13]*m[6]*m[11] - m[13]*m[7]*m[10];
  inv[4] = -m[4]*m[10]*m[15] + m[4]*m[11]*m[14] + m[8]*m[6]*m[15] - m[8]*m[7]*m[14] - m[12]*m[6]*m[11] + m[12]*m[7]*m[10];
  inv[8] = m[4]*m[9]*m[15] - m[4]*m[11]*m[13] - m[8]*m[5]*m[15] + m[8]*m[7]*m[13] + m[12]*m[5]*m[11] - m[12]*m[7]*m[9];
  inv[12] = -m[4]*m[9]*m[14] + m[4]*m[10]*m[13] + m[8]*m[5]*m[14] - m[8]*m[6]*m[13] - m[12]*m[5]*m[10] + m[12]*m[6]*m[9];
  inv[1] = -m[1]*m[10]*m[15] + m[1]*m[11]*m[14] + m[9]*m[2]*m[15] - m[9]*m[3]*m[14] - m[13]*m[2]*m[11] + m[13]*m[3]*m[10];
  inv[5] = m[0]*m[10]*m[15] - m[0]*m[11]*m[14] - m[8]*m[2]*m[15] + m[8]*m[3]*m[14] + m[12]*m[2]*m[11] - m[12]*m[3]*m[10];
  inv[9] = -m[0]*m[9]*m[15] + m[0]*m[11]*m[13] + m[8]*m[1]*m[15] - m[8]*m[3]*m[13] - m[12]*m[1]*m[11] + m[12]*m[3]*m[9];
  inv[13] = m[0]*m[9]*m[14] - m[0]*m[10]*m[13] - m[8]*m[1]*m[14] + m[8]*m[2]*m[13] + m[12]*m[1]*m[10] - m[12]*m[2]*m[9];
  inv[2] = m[1]*m[6]*m[15] - m[1]*m[7]*m[14] - m[5]*m[2]*m[15] + m[5]*m[3]*m[14] + m[13]*m[2]*m[7] - m[13]*m[3]*m[6];
  inv[6] = -m[0]*m[6]*m[15] + m[0]*m[7]*m[14] + m[4]*m[2]*m[15] - m[4]*m[3]*m[14] - m[12]*m[2]*m[7] + m[12]*m[3]*m[6];
  inv[10] = m[0]*m[5]*m[15] - m[0]*m[7]*m[13] - m[4]*m[1]*m[15] + m[4]*m[3]*m[13] + m[12]*m[1]*m[7] - m[12]*m[3]*m[5];
  inv[14] = -m[0]*m[5]*m[14] + m[0]*m[6]*m[13] + m[4]*m[1]*m[14] - m[4]*m[2]*m[13] - m[12]*m[1]*m[6] + m[12]*m[2]*m[5];
  inv[3] = -m[1]*m[6]*m[11] + m[1]*m[7]*m[10] + m[5]*m[2]*m[11] - m[5]*m[3]*m[10] - m[9]*m[2]*m[7] + m[9]*m[3]*m[6];
  inv[7] = m[0]*m[6]*m[11] - m[0]*m[7]*m[10] - m[4]*m[2]*m[11] + m[4]*m[3]*m[10] + m[8]*m[2]*m[7] - m[8]*m[3]*m[6];
  inv[11] = -m[0]*m[5]*m[11] + m[0]*m[7]*m[9] + m[4]*m[1]*m[11] - m[4]*m[3]*m[9] - m[8]*m[1]*m[7] + m[8]*m[3]*m[5];
  inv[15] = m[0]*m[5]*m[10] - m[0]*m[6]*m[9] - m[4]*m[1]*m[10] + m[4]*m[2]*m[9] + m[8]*m[1]*m[6] - m[8]*m[2]*m[5];
  const det = m[0]*inv[0] + m[1]*inv[4] + m[2]*inv[8] + m[3]*inv[12];
  if (Math.abs(det) < 1e-12) return null;
  for (let i = 0; i < 16; i++) inv[i] /= det;
  return inv;
}

function unproject(invVp, nx, ny, nz) {
  const x = invVp[0]*nx + invVp[4]*ny + invVp[8]*nz + invVp[12];
  const y = invVp[1]*nx + invVp[5]*ny + invVp[9]*nz + invVp[13];
  const z = invVp[2]*nx + invVp[6]*ny + invVp[10]*nz + invVp[14];
  const w = invVp[3]*nx + invVp[7]*ny + invVp[11]*nz + invVp[15];
  return [x / w, y / w, z / w];
}

function rayTriHit(orig, dir, v0, v1, v2) {
  const e1 = [v1[0]-v0[0], v1[1]-v0[1], v1[2]-v0[2]];
  const e2 = [v2[0]-v0[0], v2[1]-v0[1], v2[2]-v0[2]];
  const p = [dir[1]*e2[2]-dir[2]*e2[1], dir[2]*e2[0]-dir[0]*e2[2], dir[0]*e2[1]-dir[1]*e2[0]];
  const det = e1[0]*p[0] + e1[1]*p[1] + e1[2]*p[2];
  if (Math.abs(det) < 1e-7) return null;
  const inv = 1 / det;
  const tv = [orig[0]-v0[0], orig[1]-v0[1], orig[2]-v0[2]];
  const u = (tv[0]*p[0] + tv[1]*p[1] + tv[2]*p[2]) * inv;
  if (u < 0 || u > 1) return null;
  const q = [tv[1]*e1[2]-tv[2]*e1[1], tv[2]*e1[0]-tv[0]*e1[2], tv[0]*e1[1]-tv[1]*e1[0]];
  const v = (dir[0]*q[0] + dir[1]*q[1] + dir[2]*q[2]) * inv;
  if (v < 0 || u + v > 1) return null;
  const t = (e2[0]*q[0] + e2[1]*q[1] + e2[2]*q[2]) * inv;
  return t > 0.05 ? t : null;
}

export function createTwin3DRenderer(canvas, { onSelect = null, labelLayer = null, force2d = false } = {}) {
  let gl = null;
  let isWebGL2 = false;
  let mode = "2d_fallback";
  if (!force2d) {
    try {
      gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
      if (gl) { isWebGL2 = true; mode = "webgl2"; }
      else {
        gl = canvas.getContext("webgl", { antialias: true, alpha: true });
        if (gl) mode = "webgl";
      }
    } catch { gl = null; }
  }
  const uintExt = gl && !isWebGL2 ? gl.getExtension("OES_element_index_uint") : null;

  let yaw = 0.72, pitch = 0.52, distance = 18, panX = 0, panY = 0;
  let exploded = 0, visibleFloor = "all", overlay = "none", selectedId = null;
  let cameraType = "perspective", showRoof = true, transparentWalls = false, sectionY = 99;
  let modelScale = 1.0, modelYawDeg = 0.0;
  let scene = { meshes: [], labels: [], topology_flows: [], bounds: { min: [0, 0, 0], max: [10, 3, 8] } };
  let compiled = [];
  let glHandles = [];
  let lastVp = null;
  let animPhase = 0;
  let disposed = false, rafId = null, dragging = false, moved = false, lastX = 0, lastY = 0;

  let prog = null, uMvp = null, uModel = null, uColor = null, uClipY = null, uHasTex = null, uTex = null, uRough = null;
  let aPos = -1, aNorm = -1, aUv = -1;

  if (gl) {
    const vs = `attribute vec3 aPos; attribute vec3 aNorm; attribute vec2 aUv;
      uniform mat4 uMvp; uniform mat4 uModel;
      varying vec3 vWorldPos; varying vec3 vNorm; varying vec2 vUv;
      void main() {
        vec4 wp = uModel * vec4(aPos, 1.0);
        vWorldPos = wp.xyz;
        vNorm = normalize(mat3(uModel[0].xyz, uModel[1].xyz, uModel[2].xyz) * aNorm);
        vUv = aUv;
        gl_Position = uMvp * vec4(aPos, 1.0);
      }`;
    const fs = `precision mediump float;
      uniform vec4 uColor; uniform float uClipY; uniform float uHasTex; uniform sampler2D uTex; uniform float uRough;
      varying vec3 vWorldPos; varying vec3 vNorm; varying vec2 vUv;
      void main() {
        if (vWorldPos.y > uClipY) discard;
        vec3 base = uColor.rgb;
        if (uHasTex > 0.5) base = texture2D(uTex, vUv).rgb * base;
        vec3 n = normalize(vNorm);
        vec3 l = normalize(vec3(0.55, 0.85, 0.45));
        vec3 h = normalize(l + vec3(0.0, 0.3, 0.95));
        float diff = max(dot(n, l), 0.0);
        float hemi = 0.42 + 0.18 * n.y;
        float spec = pow(max(dot(n, h), 0.0), mix(48.0, 8.0, uRough)) * (1.0 - uRough) * 0.25;
        gl_FragColor = vec4(base * (hemi + 0.58 * diff) + vec3(spec), uColor.a);
      }`;
    const compile = (type, src) => { const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh); return sh; };
    prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vs));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(prog);
    gl.useProgram(prog);
    aPos = gl.getAttribLocation(prog, "aPos");
    aNorm = gl.getAttribLocation(prog, "aNorm");
    aUv = gl.getAttribLocation(prog, "aUv");
    uMvp = gl.getUniformLocation(prog, "uMvp");
    uModel = gl.getUniformLocation(prog, "uModel");
    uColor = gl.getUniformLocation(prog, "uColor");
    uClipY = gl.getUniformLocation(prog, "uClipY");
    uHasTex = gl.getUniformLocation(prog, "uHasTex");
    uTex = gl.getUniformLocation(prog, "uTex");
    uRough = gl.getUniformLocation(prog, "uRough");
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  }

  function releaseGlMeshes() {
    if (gl) {
      for (const h of glHandles) {
        if (h.posBuf) gl.deleteBuffer(h.posBuf);
        if (h.normBuf) gl.deleteBuffer(h.normBuf);
        if (h.uvBuf) gl.deleteBuffer(h.uvBuf);
        if (h.idxBuf) gl.deleteBuffer(h.idxBuf);
        if (h.tex) gl.deleteTexture(h.tex);
      }
    }
    glHandles = [];
  }

  function uploadMeshes() {
    releaseGlMeshes();
    compiled = buildArchitecturalMeshes(scene);
    if (!gl) return;
    for (const m of compiled) {
      const posBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, posBuf); gl.bufferData(gl.ARRAY_BUFFER, m.positions, gl.STATIC_DRAW);
      const normBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, normBuf); gl.bufferData(gl.ARRAY_BUFFER, m.normals, gl.STATIC_DRAW);
      const uvBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, uvBuf); gl.bufferData(gl.ARRAY_BUFFER, m.uvs, gl.STATIC_DRAW);
      const idxBuf = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
      const use32 = m.indices instanceof Uint32Array && (isWebGL2 || uintExt);
      const idxData = use32 ? m.indices : (m.indices instanceof Uint16Array ? m.indices : new Uint16Array(m.indices));
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idxData, gl.STATIC_DRAW);
      let tex = null;
      if (m.textureBitmap) {
        tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, m.textureBitmap);
      }
      glHandles.push({
        mesh: m, posBuf, normBuf, uvBuf, idxBuf, tex,
        idxCount: idxData.length, idxType: use32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
      });
    }
  }

  function colorForMesh(m) {
    if (m.object_id === selectedId) return OVERLAY_COLORS.selected;
    if (m.isGlass) return m.color;
    if (m.isRoof) return m.color;
    const base = m.color || OVERLAY_COLORS[m.kind] || OVERLAY_COLORS.room;
    const alpha = (transparentWalls && m.isWall) ? 0.28 : base[3];
    if (overlay === "temperature") {
      if (m.temp_c == null && m.kind === "room") return [OVERLAY_COLORS.unavailable[0], OVERLAY_COLORS.unavailable[1], OVERLAY_COLORS.unavailable[2], alpha];
      if (m.temp_c != null) return [...(m.temp_c >= 23 ? OVERLAY_COLORS.hot : m.temp_c >= 20 ? OVERLAY_COLORS.warm : OVERLAY_COLORS.cool).slice(0, 3), alpha];
    } else if (overlay === "humidity") {
      if (m.humidity_pct == null && m.kind === "room") return [OVERLAY_COLORS.unavailable[0], OVERLAY_COLORS.unavailable[1], OVERLAY_COLORS.unavailable[2], alpha];
      if (m.humidity_pct != null) return [...(m.humidity_pct > 65 ? OVERLAY_COLORS.hot : m.humidity_pct < 35 ? OVERLAY_COLORS.warm : OVERLAY_COLORS.cool).slice(0, 3), alpha];
    } else if (overlay === "co2" || overlay === "iaq") {
      if (m.co2_ppm == null && m.kind === "room") return [OVERLAY_COLORS.unavailable[0], OVERLAY_COLORS.unavailable[1], OVERLAY_COLORS.unavailable[2], alpha];
      if (m.co2_ppm != null) return [...(m.co2_ppm > 1000 ? OVERLAY_COLORS.hot : m.co2_ppm > 700 ? OVERLAY_COLORS.warm : OVERLAY_COLORS.occupied).slice(0, 3), alpha];
    } else if (overlay === "occupancy") {
      if (m.occupancy == null && m.kind === "room") return [OVERLAY_COLORS.unavailable[0], OVERLAY_COLORS.unavailable[1], OVERLAY_COLORS.unavailable[2], alpha];
      return [...(m.occupancy ? OVERLAY_COLORS.occupied : OVERLAY_COLORS.room).slice(0, 3), alpha];
    } else if (overlay === "lighting") {
      if (m.lighting_pct == null && m.kind === "room") return [OVERLAY_COLORS.unavailable[0], OVERLAY_COLORS.unavailable[1], OVERLAY_COLORS.unavailable[2], alpha];
      return [...(m.lighting_pct > 10 ? OVERLAY_COLORS.lit : OVERLAY_COLORS.room).slice(0, 3), alpha];
    } else if (overlay === "alarms" && m.alarm) return OVERLAY_COLORS.alarm;
    else if (overlay === "electrical_flow" && ["pv_inverter", "battery_storage", "ev_charger"].includes(m.kind)) return OVERLAY_COLORS.elecFlow;
    else if (overlay === "thermal_flow" && m.kind === "heat_pump_hvac") return OVERLAY_COLORS.thermFlow;
    else if (overlay === "water_flow" && m.kind === "water_meter") return OVERLAY_COLORS.waterFlow;
    else if (overlay === "ventilation" && m.kind === "ventilation") return OVERLAY_COLORS.cool;
    else if (overlay === "ai_decisions" && m.ai_active) return OVERLAY_COLORS.selected;
    else if (overlay === "forecasts" && m.forecast_delta != null) return m.forecast_delta >= 0 ? OVERLAY_COLORS.warm : OVERLAY_COLORS.cool;
    return [base[0], base[1], base[2], alpha];
  }

  function centerOffset() {
    const b = scene.bounds || { min: [0, 0, 0], max: [10, 3, 8] };
    return [(b.min[0] + b.max[0]) * 0.5, (b.min[1] + b.max[1]) * 0.5, (b.min[2] + b.max[2]) * 0.5];
  }

  function isMeshVisible(m) {
    if (m.isRoof && !showRoof) return false;
    if (m.isRoof) return true;
    return visibleFloor === "all" || String(m.floor_index) === String(visibleFloor);
  }

  function renderFrame() {
    if (disposed || document.hidden) { rafId = null; return; }
    rafId = null;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(300, Math.round((canvas.clientWidth || 640) * dpr));
    const h = Math.max(240, Math.round((canvas.clientHeight || 360) * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const [cx, cy, cz] = centerOffset();
    const rectW = canvas.clientWidth || 640;
    const rectH = canvas.clientHeight || 360;

    if (gl && prog) {
      gl.viewport(0, 0, w, h);
      gl.clearColor(0.95, 0.92, 0.87, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      const aspect = w / h;
      const proj = cameraType === "orthographic"
        ? mat4Ortho(-distance * 0.55 * aspect, distance * 0.55 * aspect, -distance * 0.55, distance * 0.55, -100, 200)
        : mat4Perspective(0.72, aspect, 0.2, 200);
      const view = mat4Mul(
        mat4Translate(panX, -panY, -distance),
        mat4Mul(mat4RotateX(pitch), mat4RotateY(yaw)),
      );
      const vp = mat4Mul(proj, view);
      lastVp = vp;
      const rot = mat4RotateY((modelYawDeg * Math.PI) / 180);
      const sc = new Float32Array([modelScale, 0, 0, 0, 0, modelScale, 0, 0, 0, 0, modelScale, 0, 0, 0, 0, 1]);
      const baseModel = mat4Mul(rot, sc);
      gl.uniform1f(uClipY, sectionY);

      // Opaque first, translucent glass/transparent walls second
      const ordered = [...glHandles].sort((a, b) => Number(Boolean(a.mesh.isGlass || (transparentWalls && a.mesh.isWall))) - Number(Boolean(b.mesh.isGlass || (transparentWalls && b.mesh.isWall))));
      for (const item of ordered) {
        const m = item.mesh;
        if (!isMeshVisible(m)) continue;
        const exY = m.isRoof ? Math.min(2, exploded) * 2.8 : (m.floor_index || 0) * exploded * 2.5;
        const model = mat4Mul(mat4Translate(-cx, -cy + exY, -cz), baseModel);
        gl.uniformMatrix4fv(uModel, false, model);
        gl.uniformMatrix4fv(uMvp, false, mat4Mul(vp, model));
        const col = colorForMesh(m);
        gl.uniform4f(uColor, col[0], col[1], col[2], col[3]);
        gl.uniform1f(uRough, Number(m.roughness ?? 0.72));
        if (item.tex) {
          gl.activeTexture(gl.TEXTURE0);
          gl.bindTexture(gl.TEXTURE_2D, item.tex);
          gl.uniform1i(uTex, 0);
          gl.uniform1f(uHasTex, 1.0);
        } else {
          gl.uniform1f(uHasTex, 0.0);
        }
        gl.bindBuffer(gl.ARRAY_BUFFER, item.posBuf); gl.enableVertexAttribArray(aPos); gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, item.normBuf); gl.enableVertexAttribArray(aNorm); gl.vertexAttribPointer(aNorm, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, item.uvBuf); gl.enableVertexAttribArray(aUv); gl.vertexAttribPointer(aUv, 2, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, item.idxBuf);
        gl.drawElements(gl.TRIANGLES, item.idxCount, item.idxType, 0);
      }

      if (labelLayer) {
        labelLayer.replaceChildren();
        const seen = new Set();
        const items = (scene.labels || []).length ? scene.labels : compiled.filter((m) => !m.isRoof && !m.isGlass && !m.isWall);
        for (const item of items.slice(0, 22)) {
          const oid = item.object_id;
          if (seen.has(oid)) continue;
          seen.add(oid);
          const fi = Number(item.floor_index || 0);
          if (visibleFloor !== "all" && String(fi) !== String(visibleFloor)) continue;
          const pos = item.pos || [item.box?.x ?? 0, (item.box?.y ?? 1) + (item.box?.h ?? 1) * 0.5 + 0.4, item.box?.z ?? 0];
          const exY = fi * exploded * 2.5;
          const vx = pos[0] - cx, vy = pos[1] - cy + exY, vz = pos[2] - cz;
          const px = vp[0]*vx + vp[4]*vy + vp[8]*vz + vp[12];
          const py = vp[1]*vx + vp[5]*vy + vp[9]*vz + vp[13];
          const pw = vp[3]*vx + vp[7]*vy + vp[11]*vz + vp[15];
          if (pw <= 0.1) continue;
          const sx = (px / pw * 0.5 + 0.5) * rectW;
          const sy = (1 - (py / pw * 0.5 + 0.5)) * rectH;
          if (sx < 14 || sx > rectW - 14 || sy < 14 || sy > rectH - 14) continue;
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "twin-label";
          chip.style.left = `${sx.toFixed(0)}px`;
          chip.style.top = `${sy.toFixed(0)}px`;
          chip.textContent = item.text || item.name || oid;
          chip.onclick = (ev) => {
            ev.stopPropagation();
            selectedId = oid;
            const match = compiled.find((m) => m.object_id === oid) || item;
            schedule();
            onSelect?.(match);
          };
          labelLayer.append(chip);
        }
        // Real configured topology flow badges when flow overlay is active
        if (["electrical_flow", "thermal_flow", "water_flow"].includes(overlay)) {
          const flows = (scene.topology_flows || []).filter((f) => f.domain === overlay.replace("_flow", ""));
          for (const fl of flows.slice(0, 6)) {
            const pA = fl.from_pos || [cx, cy + 1, cz], pB = fl.to_pos || [cx + 2, cy + 1, cz];
            const tPos = (animPhase % 1);
            const vx = (pA[0] + (pB[0] - pA[0]) * tPos) - cx;
            const vy = (pA[1] + (pB[1] - pA[1]) * tPos) - cy;
            const vz = (pA[2] + (pB[2] - pA[2]) * tPos) - cz;
            const px = vp[0]*vx + vp[4]*vy + vp[8]*vz + vp[12];
            const py = vp[1]*vx + vp[5]*vy + vp[9]*vz + vp[13];
            const pw = vp[3]*vx + vp[7]*vy + vp[11]*vz + vp[15];
            if (pw <= 0.1) continue;
            const dot = document.createElement("span");
            dot.className = "twin-label";
            dot.style.left = `${((px / pw * 0.5 + 0.5) * rectW).toFixed(0)}px`;
            dot.style.top = `${((1 - (py / pw * 0.5 + 0.5)) * rectH).toFixed(0)}px`;
            dot.textContent = fl.label || `${fl.value ?? "—"}`;
            labelLayer.append(dot);
          }
        }
      }
    } else {
      // Upgraded 2D Canvas concave-polygon isometric fallback with labels
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#F5EEE2";
      ctx.fillRect(0, 0, w, h);
      const scale = Math.max(8, 240 / Math.max(6, distance));
      const iso = (x, y, z, fi) => [
        w * 0.5 + (((x - cx) - (z - cz)) + panX) * scale,
        h * 0.55 + (((x - cx) + (z - cz)) * 0.5 - (y - cy + fi * exploded * 2.5) - panY) * scale,
      ];
      if (labelLayer) labelLayer.replaceChildren();
      const raw = (scene.meshes || []).filter((m) => visibleFloor === "all" || String(m.floor_index || 0) === String(visibleFloor));
      for (const m of raw) {
        const fi = Number(m.floor_index || 0);
        const col = colorForMesh(m);
        ctx.fillStyle = `rgba(${Math.round(col[0]*255)},${Math.round(col[1]*255)},${Math.round(col[2]*255)},${col[3]})`;
        ctx.strokeStyle = "rgba(18,26,51,0.55)";
        ctx.lineWidth = Math.max(1, dpr);
        let lx, ly;
        if (m.kind === "room" && Array.isArray(m.polygon) && m.polygon.length >= 3) {
          ctx.beginPath();
          m.polygon.forEach((p, idx) => {
            const [sx, sy] = iso(p[0], Number(m.elevation_m || 0), p[1], fi);
            if (idx === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
          });
          ctx.closePath(); ctx.fill(); ctx.stroke();
          const mx = m.polygon.reduce((a, p) => a + p[0], 0) / m.polygon.length;
          const mz = m.polygon.reduce((a, p) => a + p[1], 0) / m.polygon.length;
          [lx, ly] = iso(mx, Number(m.elevation_m || 0) + 1.5, mz, fi);
        } else {
          const b = m.box || { x: 0, y: 0.6, z: 0, w: 1, h: 1.2, d: 1 };
          const [sx, sy] = iso(b.x, b.y, b.z, fi);
          const bw = b.w * scale * 0.8, bh = b.h * scale * 0.55;
          ctx.fillRect(sx - bw * 0.5, sy - bh * 0.5, bw, bh);
          ctx.strokeRect(sx - bw * 0.5, sy - bh * 0.5, bw, bh);
          lx = sx; ly = sy - bh * 0.5 - 6;
        }
        if (labelLayer) {
          const sxr = rectW / w, syr = rectH / h;
          const chip = document.createElement("button");
          chip.type = "button"; chip.className = "twin-label";
          chip.style.left = `${Math.max(20, Math.min(rectW - 20, lx * sxr)).toFixed(0)}px`;
          chip.style.top = `${Math.max(20, Math.min(rectH - 20, ly * syr)).toFixed(0)}px`;
          chip.textContent = m.name || m.object_id;
          chip.onclick = () => { selectedId = m.object_id; schedule(); onSelect?.(m); };
          labelLayer.append(chip);
        }
      }
    }
  }

  function schedule() {
    if (!disposed && !document.hidden && rafId === null) rafId = requestAnimationFrame(renderFrame);
  }

  function pickAt(clientX, clientY) {
    if (!lastVp || !glHandles.length) return;
    const invVp = mat4Invert(lastVp);
    if (!invVp) return;
    const rect = canvas.getBoundingClientRect();
    const nx = ((clientX - rect.left) / rect.width) * 2 - 1;
    const ny = 1 - ((clientY - rect.top) / rect.height) * 2;
    const nearP = unproject(invVp, nx, ny, -1);
    const farP = unproject(invVp, nx, ny, 1);
    const dLen = Math.hypot(farP[0]-nearP[0], farP[1]-nearP[1], farP[2]-nearP[2]) || 1;
    const dir = [(farP[0]-nearP[0])/dLen, (farP[1]-nearP[1])/dLen, (farP[2]-nearP[2])/dLen];
    const [cx, cy, cz] = centerOffset();
    let bestT = Infinity, bestMesh = null;
    for (const { mesh } of glHandles) {
      if (!isMeshVisible(mesh) || mesh.isRoof) continue;
      const exY = (mesh.floor_index || 0) * exploded * 2.5;
      const pos = mesh.positions, idx = mesh.indices;
      for (let i = 0; i < idx.length; i += 3) {
        const a = idx[i]*3, b = idx[i+1]*3, c = idx[i+2]*3;
        const v0 = [pos[a]-cx, pos[a+1]-cy+exY, pos[a+2]-cz];
        const v1 = [pos[b]-cx, pos[b+1]-cy+exY, pos[b+2]-cz];
        const v2 = [pos[c]-cx, pos[c+1]-cy+exY, pos[c+2]-cz];
        const hit = rayTriHit(nearP, dir, v0, v1, v2);
        if (hit !== null && hit < bestT) { bestT = hit; bestMesh = mesh; }
      }
    }
    if (bestMesh) {
      selectedId = bestMesh.object_id;
      schedule();
      onSelect?.(bestMesh);
    }
  }

  const onDown = (ev) => { dragging = true; moved = false; lastX = ev.clientX; lastY = ev.clientY; };
  const onMove = (ev) => {
    if (!dragging) return;
    const dx = ev.clientX - lastX, dy = ev.clientY - lastY;
    if (Math.hypot(dx, dy) > 2) moved = true;
    lastX = ev.clientX; lastY = ev.clientY;
    if (ev.shiftKey) { panX += dx * 0.03; panY += dy * 0.03; }
    else { yaw += dx * 0.008; pitch = Math.max(0.12, Math.min(1.48, pitch + dy * 0.008)); }
    schedule();
  };
  const onUp = (ev) => {
    if (dragging && !moved) pickAt(ev.clientX, ev.clientY);
    dragging = false;
  };
  const onWheel = (ev) => { ev.preventDefault(); distance = Math.max(4, Math.min(60, distance + ev.deltaY * 0.02)); schedule(); };
  const onVis = () => { if (!document.hidden) schedule(); };
  canvas.addEventListener("pointerdown", onDown);
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  document.addEventListener("visibilitychange", onVis);

  const flowTimer = setInterval(() => {
    if (!disposed && !document.hidden && ["electrical_flow", "thermal_flow", "water_flow"].includes(overlay)) {
      animPhase += 0.08;
      schedule();
    }
  }, 180);

  uploadMeshes();
  schedule();

  return {
    mode,
    setScene(next) { scene = next || scene; uploadMeshes(); schedule(); },
    setOverlay(next) { overlay = next || "none"; schedule(); },
    setVisibleFloor(next) { visibleFloor = next; schedule(); },
    setExploded(val) { exploded = Math.max(0, Math.min(2, Number(val) || 0)); schedule(); },
    setCameraType(type) { cameraType = type === "orthographic" ? "orthographic" : "perspective"; schedule(); },
    setShowRoof(val) { showRoof = Boolean(val); schedule(); },
    setTransparentWalls(val) { transparentWalls = Boolean(val); schedule(); },
    setSectionY(val) { sectionY = Number.isFinite(Number(val)) ? Number(val) : 99; schedule(); },
    setModelTransform(scale, yawDeg) { modelScale = Math.max(0.1, Math.min(10, Number(scale) || 1)); modelYawDeg = Number(yawDeg) || 0; schedule(); },
    setPreset(name) {
      if (name === "iso-nw") { yaw = 0.72; pitch = 0.52; distance = 18; }
      else if (name === "iso-ne") { yaw = -0.72; pitch = 0.52; distance = 18; }
      else if (name === "south") { yaw = 0; pitch = 0.22; distance = 16; }
      else if (name === "top") { yaw = 0; pitch = 1.45; distance = 22; }
      else { yaw = 0.72; pitch = 0.52; distance = 18; panX = 0; panY = 0; }
      schedule();
    },
    dispose() {
      disposed = true;
      clearInterval(flowTimer);
      if (rafId !== null) cancelAnimationFrame(rafId);
      canvas.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      canvas.removeEventListener("wheel", onWheel);
      document.removeEventListener("visibilitychange", onVis);
      releaseGlMeshes();
      if (gl && prog) gl.deleteProgram(prog);
    },
  };
}
