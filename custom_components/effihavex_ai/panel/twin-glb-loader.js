// Locally bundled zero-fetch binary GLB 2.0 / embedded glTF 2.0 triangle-mesh loader (Alpha.9).
// Strictly offline: rejects >16 MiB payloads and any http(s)/file/javascript external URIs.

const MAX_BYTES = 16 * 1024 * 1024;
const MAX_TEXTURES = 16;
const MAX_TRIANGLES = 250_000;

const COMP_BYTES = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_COMPS = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };

function mat4Identity() {
  return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
}

function mat4Mul(a, b) {
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    }
  }
  return o;
}

function nodeLocalMatrix(node) {
  if (Array.isArray(node.matrix) && node.matrix.length === 16) return new Float32Array(node.matrix);
  const t = Array.isArray(node.translation) ? node.translation : [0, 0, 0];
  const r = Array.isArray(node.rotation) ? node.rotation : [0, 0, 0, 1]; // x,y,z,w
  const s = Array.isArray(node.scale) ? node.scale : [1, 1, 1];
  const [qx, qy, qz, qw] = r;
  const x2 = qx + qx, y2 = qy + qy, z2 = qz + qz;
  const xx = qx * x2, xy = qx * y2, xz = qx * z2;
  const yy = qy * y2, yz = qy * z2, zz = qz * z2;
  const wx = qw * x2, wy = qw * y2, wz = qw * z2;
  return new Float32Array([
    (1 - (yy + zz)) * s[0], (xy + wz) * s[0], (xz - wy) * s[0], 0,
    (xy - wz) * s[1], (1 - (xx + zz)) * s[1], (yz + wx) * s[1], 0,
    (xz + wy) * s[2], (yz - wx) * s[2], (1 - (xx + yy)) * s[2], 0,
    t[0], t[1], t[2], 1,
  ]);
}

function transformPoint(m, x, y, z) {
  return [
    m[0] * x + m[4] * y + m[8] * z + m[12],
    m[1] * x + m[5] * y + m[9] * z + m[13],
    m[2] * x + m[6] * y + m[10] * z + m[14],
  ];
}

function transformNormal(m, nx, ny, nz) {
  const rx = m[0] * nx + m[4] * ny + m[8] * nz;
  const ry = m[1] * nx + m[5] * ny + m[9] * nz;
  const rz = m[2] * nx + m[6] * ny + m[10] * nz;
  const len = Math.hypot(rx, ry, rz) || 1;
  return [rx / len, ry / len, rz / len];
}

function decodeBase64(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function validateExternalUris(doc) {
  for (const key of ["buffers", "images"]) {
    for (const item of doc[key] || []) {
      const uri = String(item?.uri || "").trim().toLowerCase();
      if (uri && !/^data:(application\/(octet-stream|gltf-buffer)|image\/(png|jpeg));base64,/.test(uri)) {
        throw new Error(`External URI forbidden in glTF (${key})`);
      }
    }
  }
}

function readAccessor(doc, binBytes, accIndex) {
  const acc = doc.accessors?.[accIndex];
  if (!acc || acc.bufferView == null) return null;
  const bv = doc.bufferViews?.[acc.bufferView];
  if (!bv) return null;
  const compSize = COMP_BYTES[acc.componentType];
  const compCount = TYPE_COMPS[acc.type];
  if (!compSize || !compCount) return null;
  const count = Number(acc.count || 0);
  const byteOffset = Number(bv.byteOffset || 0) + Number(acc.byteOffset || 0);
  const stride = Number(bv.byteStride || 0) || compSize * compCount;
  if (byteOffset < 0 || byteOffset + Math.max(0, count - 1) * stride + compSize * compCount > binBytes.byteLength) {
    throw new Error("Accessor exceeds binary buffer bounds");
  }
  const dv = new DataView(binBytes.buffer, binBytes.byteOffset, binBytes.byteLength);
  const isInt = acc.componentType !== 5126;
  const out = isInt ? new Uint32Array(count * compCount) : new Float32Array(count * compCount);
  for (let i = 0; i < count; i++) {
    const base = byteOffset + i * stride;
    for (let k = 0; k < compCount; k++) {
      const off = base + k * compSize;
      if (acc.componentType === 5126) out[i * compCount + k] = dv.getFloat32(off, true);
      else if (acc.componentType === 5125) out[i * compCount + k] = dv.getUint32(off, true);
      else if (acc.componentType === 5123) out[i * compCount + k] = dv.getUint16(off, true);
      else if (acc.componentType === 5121) out[i * compCount + k] = dv.getUint8(off);
      else if (acc.componentType === 5122) out[i * compCount + k] = dv.getInt16(off, true);
      else out[i * compCount + k] = dv.getInt8(off);
    }
  }
  return out;
}

function computeFaceNormals(pos, idx) {
  const norm = new Float32Array(pos.length);
  for (let i = 0; i < idx.length; i += 3) {
    const a = idx[i] * 3, b = idx[i + 1] * 3, c = idx[i + 2] * 3;
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    for (const v of [a, b, c]) { norm[v] += nx; norm[v + 1] += ny; norm[v + 2] += nz; }
  }
  for (let i = 0; i < norm.length; i += 3) {
    const l = Math.hypot(norm[i], norm[i + 1], norm[i + 2]) || 1;
    norm[i] /= l; norm[i + 1] /= l; norm[i + 2] /= l;
  }
  return norm;
}

export async function parseGlbScene(arrayBuffer) {
  if (!(arrayBuffer instanceof ArrayBuffer) || arrayBuffer.byteLength < 20) {
    throw new Error("Invalid GLB buffer");
  }
  if (arrayBuffer.byteLength > MAX_BYTES) {
    throw new Error("GLB exceeds 16 MiB safety limit");
  }
  const view = new DataView(arrayBuffer);
  const magic = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3));
  let doc;
  let binBytes = new Uint8Array(0);

  if (magic === "glTF") {
    const version = view.getUint32(4, true);
    const totalLen = view.getUint32(8, true);
    if (version !== 2 || totalLen !== arrayBuffer.byteLength) {
      throw new Error("Unsupported or corrupt GLB v2 header");
    }
    let off = 12;
    while (off + 8 <= arrayBuffer.byteLength) {
      const cLen = view.getUint32(off, true);
      const cType = view.getUint32(off + 4, true);
      off += 8;
      if (off + cLen > arrayBuffer.byteLength) throw new Error("Truncated GLB chunk");
      if (cType === 0x4E4F534A) {
        doc = JSON.parse(new TextDecoder().decode(new Uint8Array(arrayBuffer, off, cLen)));
      } else if (cType === 0x004E4942) {
        binBytes = new Uint8Array(arrayBuffer, off, cLen);
      }
      off += cLen;
    }
  } else {
    // Support self-contained glTF 2.0 JSON with embedded data URIs only.
    doc = JSON.parse(new TextDecoder().decode(new Uint8Array(arrayBuffer)));
    const uri = String(doc?.buffers?.[0]?.uri || "");
    if (uri.startsWith("data:")) {
      const comma = uri.indexOf(",");
      binBytes = decodeBase64(uri.slice(comma + 1));
    }
  }

  if (!doc || String(doc.asset?.version || "") !== "2.0") {
    throw new Error("Unsupported glTF asset version (expected 2.0)");
  }
  validateExternalUris(doc);

  // Decode bounded embedded textures (bufferView or data URI) offline only.
  const textures = [];
  const imgList = (doc.images || []).slice(0, MAX_TEXTURES);
  for (let i = 0; i < imgList.length; i++) {
    const img = imgList[i];
    let bytes = null;
    const mime = String(img.mimeType || "image/png");
    if (img.bufferView != null && doc.bufferViews?.[img.bufferView]) {
      const bv = doc.bufferViews[img.bufferView];
      const start = Number(bv.byteOffset || 0);
      const len = Number(bv.byteLength || 0);
      if (start + len <= binBytes.byteLength) bytes = binBytes.slice(start, start + len);
    } else if (String(img.uri || "").startsWith("data:")) {
      const comma = img.uri.indexOf(",");
      bytes = decodeBase64(img.uri.slice(comma + 1));
    }
    if (bytes && typeof createImageBitmap === "function") {
      try {
        const bmp = await createImageBitmap(new Blob([bytes], { type: mime }));
        textures.push(bmp);
      } catch { textures.push(null); }
    } else {
      textures.push(null);
    }
  }

  const meshes = [];
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  let totalTris = 0;

  const seen = new Set();
  const visit = (nodeIdx, parentMat, depth = 0) => {
    if (depth >= 64 || seen.has(nodeIdx) || seen.size >= 4096) throw new Error("Invalid GLB tree");
    seen.add(nodeIdx);
    const node = doc.nodes?.[nodeIdx];
    if (!node) return;
    const worldMat = mat4Mul(parentMat, nodeLocalMatrix(node));
    const nodeName = String(node.name || `Node_${nodeIdx}`);
    if (node.mesh != null && doc.meshes?.[node.mesh]) {
      const gltfMesh = doc.meshes[node.mesh];
      (gltfMesh.primitives || []).forEach((prim, pIdx) => {
        if (prim.mode != null && prim.mode !== 4) return; // triangles only
        const posRaw = readAccessor(doc, binBytes, prim.attributes?.POSITION);
        if (!posRaw || posRaw.length < 9) return;
        const vertCount = posRaw.length / 3;
        let idxArr = prim.indices != null ? readAccessor(doc, binBytes, prim.indices) : null;
        if (!idxArr) {
          idxArr = new Uint32Array(vertCount);
          for (let i = 0; i < vertCount; i++) idxArr[i] = i;
        }
        totalTris += Math.floor(idxArr.length / 3);
        if (totalTris > MAX_TRIANGLES) throw new Error(`GLB exceeds ${MAX_TRIANGLES} triangle safety cap`);
        const normRaw = prim.attributes?.NORMAL != null ? readAccessor(doc, binBytes, prim.attributes.NORMAL) : null;
        const uvRaw = prim.attributes?.TEXCOORD_0 != null ? readAccessor(doc, binBytes, prim.attributes.TEXCOORD_0) : null;
        const pos = new Float32Array(posRaw.length);
        const norm = new Float32Array(posRaw.length);
        for (let i = 0; i < vertCount; i++) {
          const [wx, wy, wz] = transformPoint(worldMat, posRaw[i * 3], posRaw[i * 3 + 1], posRaw[i * 3 + 2]);
          pos[i * 3] = wx; pos[i * 3 + 1] = wy; pos[i * 3 + 2] = wz;
          minX = Math.min(minX, wx); maxX = Math.max(maxX, wx);
          minY = Math.min(minY, wy); maxY = Math.max(maxY, wy);
          minZ = Math.min(minZ, wz); maxZ = Math.max(maxZ, wz);
          if (normRaw) {
            const [nx, ny, nz] = transformNormal(worldMat, normRaw[i * 3], normRaw[i * 3 + 1], normRaw[i * 3 + 2]);
            norm[i * 3] = nx; norm[i * 3 + 1] = ny; norm[i * 3 + 2] = nz;
          }
        }
        const finalNorm = normRaw ? norm : computeFaceNormals(pos, idxArr);
        const uvs = uvRaw ? new Float32Array(uvRaw) : new Float32Array(vertCount * 2);
        const matDef = doc.materials?.[prim.material] || {};
        const pbr = matDef.pbrMetallicRoughness || {};
        const baseColor = Array.isArray(pbr.baseColorFactor) ? pbr.baseColorFactor : [0.76, 0.72, 0.65, 1.0];
        const texIdx = pbr.baseColorTexture?.index != null ? doc.textures?.[pbr.baseColorTexture.index]?.source : null;
        meshes.push({
          object_id: `n${nodeIdx}p${pIdx}`,
          name: nodeName,
          kind: "glb_mesh",
          floor_index: 0,
          positions: pos,
          normals: finalNorm,
          uvs,
          indices: idxArr,
          color: baseColor,
          metallic: Number(pbr.metallicFactor ?? 0.1),
          roughness: Number(pbr.roughnessFactor ?? 0.7),
          textureBitmap: texIdx != null ? (textures[texIdx] || null) : null,
        });
      });
    }
    for (const childIdx of node.children || []) visit(childIdx, worldMat, depth + 1);
  };

  const sceneIdx = Number(doc.scene || 0);
  const roots = doc.scenes?.[sceneIdx]?.nodes || (doc.nodes?.length ? [0] : []);
  for (const rIdx of roots) visit(rIdx, mat4Identity());

  if (!totalTris || ![minX, minY, minZ, maxX, maxY, maxZ].every(Number.isFinite)) {
    throw new Error("No usable GLB triangles");
  }
  return {
    source: "glb_v2_meshes",
    meshCount: meshes.length,
    triangleCount: totalTris,
    nodeCount: (doc.nodes || []).length,
    materialCount: (doc.materials || []).length,
    textureCount: textures.filter(Boolean).length,
    meshes,
    bounds: { min: [minX, minY, minZ], max: [maxX, maxY, maxZ] },
  };
}
