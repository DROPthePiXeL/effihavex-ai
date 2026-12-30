// Concave polygon ear-clipping triangulator & architectural 3D mesh builder (Alpha.9).
// Produces real indexed triangle meshes with floor slabs, thick walls, door/window cutouts,
// window glazing quads, and configurable roofs (flat, gable, hip). Zero external deps.

function cross2(a, b, c) {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
}

function signedArea(poly) {
  let s = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return s * 0.5;
}

function ptInTri(p, a, b, c) {
  return cross2(a, b, p) >= -1e-9 && cross2(b, c, p) >= -1e-9 && cross2(c, a, p) >= -1e-9;
}

export function triangulateConcave(points) {
  const n = points.length;
  if (n < 3) return [];
  if (n === 3) return [[0, 1, 2]];
  const idx = signedArea(points) >= 0 ? [...Array(n).keys()] : [...Array(n).keys()].reverse();
  const tris = [];
  let guard = 0;
  while (idx.length > 3 && guard < n * n + 8) {
    guard += 1;
    let clipped = false;
    for (let i = 0; i < idx.length; i++) {
      const i0 = idx[(i - 1 + idx.length) % idx.length], i1 = idx[i], i2 = idx[(i + 1) % idx.length];
      const a = points[i0], b = points[i1], c = points[i2];
      if (cross2(a, b, c) <= 1e-9) continue;
      if (idx.some((k) => k !== i0 && k !== i1 && k !== i2 && ptInTri(points[k], a, b, c))) continue;
      tris.push([i0, i1, i2]);
      idx.splice(i, 1);
      clipped = true;
      break;
    }
    if (!clipped) break;
  }
  if (idx.length === 3) tris.push([idx[0], idx[1], idx[2]]);
  return tris;
}

class MeshBuilder {
  constructor() { this.pos = []; this.norm = []; this.uv = []; this.idx = []; }
  quad(p0, p1, p2, p3, n) {
    const base = this.pos.length / 3;
    for (const p of [p0, p1, p2, p3]) { this.pos.push(p[0], p[1], p[2]); this.norm.push(n[0], n[1], n[2]); }
    this.uv.push(0, 0, 1, 0, 1, 1, 0, 1);
    this.idx.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  tri(p0, p1, p2, n) {
    const base = this.pos.length / 3;
    for (const p of [p0, p1, p2]) { this.pos.push(p[0], p[1], p[2]); this.norm.push(n[0], n[1], n[2]); }
    this.uv.push(0, 0, 1, 0, 0.5, 1);
    this.idx.push(base, base + 1, base + 2);
  }
  box(cx, cy, cz, w, h, d) {
    const x0 = cx - w / 2, x1 = cx + w / 2, y0 = cy - h / 2, y1 = cy + h / 2, z0 = cz - d / 2, z1 = cz + d / 2;
    this.quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [0, 0, 1]);
    this.quad([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [0, 0, -1]);
    this.quad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], [0, 1, 0]);
    this.quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [0, -1, 0]);
    this.quad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [1, 0, 0]);
    this.quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [-1, 0, 0]);
  }
  // Extrude a rectangular wall prism segment between [ax,az] and [bx,bz], height [y0,y1], thickness t.
  wallSegment(a, b, nx, nz, y0, y1, halfT) {
    if (y1 - y0 < 0.01) return;
    const oA = [a[0] + nx * halfT, a[1] + nz * halfT];
    const oB = [b[0] + nx * halfT, b[1] + nz * halfT];
    const iA = [a[0] - nx * halfT, a[1] - nz * halfT];
    const iB = [b[0] - nx * halfT, b[1] - nz * halfT];
    const dx = b[0] - a[0], dz = b[1] - a[1], len = Math.hypot(dx, dz) || 1;
    const tx = dx / len, tz = dz / len;
    this.quad([oA[0], y0, oA[1]], [oB[0], y0, oB[1]], [oB[0], y1, oB[1]], [oA[0], y1, oA[1]], [nx, 0, nz]);
    this.quad([iB[0], y0, iB[1]], [iA[0], y0, iA[1]], [iA[0], y1, iA[1]], [iB[0], y1, iB[1]], [-nx, 0, -nz]);
    this.quad([oA[0], y1, oA[1]], [oB[0], y1, oB[1]], [iB[0], y1, iB[1]], [iA[0], y1, iA[1]], [0, 1, 0]);
    this.quad([iA[0], y0, iA[1]], [iB[0], y0, iB[1]], [oB[0], y0, oB[1]], [oA[0], y0, oA[1]], [0, -1, 0]);
    this.quad([iA[0], y0, iA[1]], [oA[0], y0, oA[1]], [oA[0], y1, oA[1]], [iA[0], y1, iA[1]], [-tx, 0, -tz]);
    this.quad([oB[0], y0, oB[1]], [iB[0], y0, iB[1]], [iB[0], y1, iB[1]], [oB[0], y1, oB[1]], [tx, 0, tz]);
  }
  build() {
    return {
      positions: new Float32Array(this.pos),
      normals: new Float32Array(this.norm),
      uvs: new Float32Array(this.uv),
      indices: this.pos.length / 3 > 65535 ? new Uint32Array(this.idx) : new Uint16Array(this.idx),
    };
  }
}

export function buildArchitecturalMeshes(scene) {
  const out = [];
  const rawMeshes = scene?.meshes || [];
  for (const m of rawMeshes) {
    if (m.positions && m.indices) { out.push(m); continue; } // already GLB triangle mesh
    if (m.kind === "room" && Array.isArray(m.polygon) && m.polygon.length >= 3) {
      const poly = m.polygon;
      const elev = Number(m.elevation_m || 0);
      const h = Number(m.ceiling_height_m || m.box?.h || 2.7);
      const halfT = Number(m.wall_thickness_m || 0.24) * 0.5;
      const tris = Array.isArray(m.triangles) && m.triangles.length ? m.triangles : triangulateConcave(poly);

      // Floor slab (concave triangulated)
      const fb = new MeshBuilder();
      for (const [i0, i1, i2] of tris) {
        const a = poly[i0], b = poly[i1], c = poly[i2];
        fb.tri([a[0], elev + 0.04, a[1]], [b[0], elev + 0.04, b[1]], [c[0], elev + 0.04, c[1]], [0, 1, 0]);
      }
      out.push({
        ...m, ...fb.build(),
        object_id: m.object_id, isRoomFloor: true,
        color: [0.80, 0.77, 0.71, 0.96], metallic: 0.0, roughness: 0.85,
      });

      // Thick walls with geometric door & window cutouts
      const wb = new MeshBuilder();
      const gb = new MeshBuilder(); // glazing panes
      const openingsByWall = new Map();
      for (const d of m.doors || []) {
        const wi = Number(d.wall_index ?? 0) % poly.length;
        if (!openingsByWall.has(wi)) openingsByWall.set(wi, []);
        openingsByWall.get(wi).push({ kind: "door", offset: Number(d.offset_m ?? 0.5), width: Number(d.width_m ?? 0.9), height: Number(d.height_m ?? 2.05), sill: 0 });
      }
      for (const w of m.windows || []) {
        const wi = Number(w.wall_index ?? 0) % poly.length;
        if (!openingsByWall.has(wi)) openingsByWall.set(wi, []);
        openingsByWall.get(wi).push({ kind: "window", offset: Number(w.offset_m ?? 0.8), width: Number(w.width_m ?? 1.4), height: Number(w.height_m ?? 1.3), sill: Number(w.sill_m ?? 0.9) });
      }
      const sgn = signedArea(poly) >= 0 ? 1 : -1;
      for (let i = 0; i < poly.length; i++) {
        const a = poly[i], b = poly[(i + 1) % poly.length];
        const dx = b[0] - a[0], dz = b[1] - a[1], len = Math.hypot(dx, dz);
        if (len < 0.05) continue;
        const tx = dx / len, tz = dz / len;
        const nx = sgn * (tz), nz = sgn * (-tx);
        const ops = (openingsByWall.get(i) || []).filter((o) => o.offset < len - 0.1).sort((x, y) => x.offset - y.offset);
        let cur = 0;
        const ptAt = (s) => [a[0] + tx * s, a[1] + tz * s];
        for (const op of ops) {
          const s0 = Math.max(cur, op.offset);
          const s1 = Math.min(len, op.offset + op.width);
          if (s0 > cur + 0.02) wb.wallSegment(ptAt(cur), ptAt(s0), nx, nz, elev, elev + h, halfT);
          if (s1 > s0 + 0.05) {
            if (op.sill > 0.02) wb.wallSegment(ptAt(s0), ptAt(s1), nx, nz, elev, elev + op.sill, halfT);
            const topY = Math.min(h, op.sill + op.height);
            if (h - topY > 0.02) wb.wallSegment(ptAt(s0), ptAt(s1), nx, nz, elev + topY, elev + h, halfT);
            if (op.kind === "window") {
              const p0 = ptAt(s0), p1 = ptAt(s1);
              gb.quad([p0[0], elev + op.sill, p0[1]], [p1[0], elev + op.sill, p1[1]], [p1[0], elev + topY, p1[1]], [p0[0], elev + topY, p0[1]], [nx, 0, nz]);
            }
          }
          cur = Math.max(cur, s1);
        }
        if (len - cur > 0.02) wb.wallSegment(ptAt(cur), ptAt(len), nx, nz, elev, elev + h, halfT);
      }
      if (wb.idx.length) {
        out.push({
          ...m, ...wb.build(),
          object_id: m.object_id, isWall: true,
          color: [0.85, 0.81, 0.75, 0.88], metallic: 0.0, roughness: 0.78,
        });
      }
      if (gb.idx.length) {
        out.push({
          ...m, ...gb.build(),
          object_id: `${m.object_id}_glass`, isGlass: true,
          color: [0.45, 0.73, 0.90, 0.40], metallic: 0.25, roughness: 0.1,
        });
      }
      continue;
    }

    // Equipment / sensor / fallback box mesh
    const b = m.box || { x: 0, y: 0.6, z: 0, w: 1, h: 1.2, d: 1 };
    const mb = new MeshBuilder();
    mb.box(b.x, b.y, b.z, b.w, b.h, b.d);
    out.push({ ...m, ...mb.build(), color: m.color || null, metallic: 0.2, roughness: 0.55 });
  }

  // Optional configurable roof mesh (flat / gable / hip)
  const roof = scene?.roof;
  if (roof && roof.type && roof.type !== "none" && scene?.bounds) {
    const [x0, , z0] = scene.bounds.min;
    const [x1, yMax, z1] = scene.bounds.max;
    const rb = new MeshBuilder();
    const pad = 0.25;
    const rx0 = x0 - pad, rx1 = x1 + pad, rz0 = z0 - pad, rz1 = z1 + pad;
    if (roof.type === "flat") {
      rb.box((rx0 + rx1) * 0.5, yMax + 0.14, (rz0 + rz1) * 0.5, rx1 - rx0, 0.22, rz1 - rz0);
    } else {
      const pitch = Math.max(10, Math.min(50, Number(roof.pitch_deg || 28)));
      const rise = Math.max(0.8, Math.min(4.5, ((rz1 - rz0) * 0.5) * Math.tan((pitch * Math.PI) / 180)));
      const zMid = (rz0 + rz1) * 0.5;
      if (roof.type === "hip") {
        const inset = Math.min((rx1 - rx0) * 0.35, (rz1 - rz0) * 0.45);
        rb.quad([rx0, yMax, rz1], [rx1, yMax, rz1], [rx1 - inset, yMax + rise, zMid], [rx0 + inset, yMax + rise, zMid], [0, 0.7, 0.7]);
        rb.quad([rx1, yMax, rz0], [rx0, yMax, rz0], [rx0 + inset, yMax + rise, zMid], [rx1 - inset, yMax + rise, zMid], [0, 0.7, -0.7]);
        rb.tri([rx0, yMax, rz0], [rx0, yMax, rz1], [rx0 + inset, yMax + rise, zMid], [-0.7, 0.7, 0]);
        rb.tri([rx1, yMax, rz1], [rx1, yMax, rz0], [rx1 - inset, yMax + rise, zMid], [0.7, 0.7, 0]);
      } else {
        rb.quad([rx0, yMax, rz1], [rx1, yMax, rz1], [rx1, yMax + rise, zMid], [rx0, yMax + rise, zMid], [0, 0.75, 0.66]);
        rb.quad([rx1, yMax, rz0], [rx0, yMax, rz0], [rx0, yMax + rise, zMid], [rx1, yMax + rise, zMid], [0, 0.75, -0.66]);
        rb.tri([rx0, yMax, rz0], [rx0, yMax, rz1], [rx0, yMax + rise, zMid], [-1, 0, 0]);
        rb.tri([rx1, yMax, rz1], [rx1, yMax, rz0], [rx1, yMax + rise, zMid], [1, 0, 0]);
      }
    }
    out.push({
      object_id: "__roof__", name: "Roof", kind: "roof", floor_index: 99, isRoof: true,
      ...rb.build(), color: [0.34, 0.37, 0.44, 0.88], metallic: 0.1, roughness: 0.75,
    });
  }
  return out;
}
