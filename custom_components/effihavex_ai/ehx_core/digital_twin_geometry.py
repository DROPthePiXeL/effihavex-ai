"""Canonical Digital Twin & 2D Floor Plan Geometry Engine (P06 / Alpha.9).

Pure Python stdlib only. Geometry is ALWAYS optional; buildings without floor
plans or 3D meshes remain fully functional. Provides:
  - Shoelace polygon area & volume calculation
  - Self-intersection & room-overlap detection
  - Door/window opening validation (offset, width, height, sill vs wall/ceiling)
  - Floor elevation monotonicity, roof & material metadata validation
  - Pure-Python ear-clipping concave polygon triangulation
  - Shared 3D extrusion descriptors (exact polygon + cutouts + roof + flows)
  - Binary GLB/glTF 2.0 header & security validation (<=16 MiB, no external URIs)
"""

from __future__ import annotations

from hashlib import sha256
import json
from math import hypot, isfinite
import re
import struct
from typing import Any, Sequence

MAX_GEOMETRY_BYTES = 16 * 1024 * 1024  # 16 MiB safety cap
ALLOWED_GEOMETRY_EXTENSIONS = frozenset({".glb", ".gltf", ".json"})
ALLOWED_ROOF_TYPES = frozenset({"flat", "gable", "hip", "none"})
_ENTITY_ID_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def polygon_area_m2(points: Sequence[Sequence[float]]) -> float:
    """Compute unsigned area of a 2D polygon in m² using the shoelace formula."""
    if len(points) < 3:
        return 0.0
    return round(abs(_signed_area(points)), 4)


def _signed_area(points: Sequence[Sequence[float]]) -> float:
    total = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = float(points[i][0]), float(points[i][1])
        x2, y2 = float(points[(i + 1) % n][0]), float(points[(i + 1) % n][1])
        if not all(isfinite(v) for v in (x1, y1, x2, y2)):
            raise ValueError("polygon vertex coordinates must be finite")
        total += x1 * y2 - x2 * y1
    return total * 0.5


def room_volume_m3(area_m2: float, ceiling_height_m: float) -> float:
    if not isfinite(area_m2) or area_m2 < 0:
        raise ValueError("area_m2 must be non-negative")
    if not isfinite(ceiling_height_m) or not 1.8 <= ceiling_height_m <= 8.0:
        raise ValueError("ceiling_height_m must be between 1.8 and 8.0 m")
    return round(area_m2 * ceiling_height_m, 4)


def _cross2(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, px: float, py: float, eps: float = 1e-9) -> bool:
    return (
        min(ax, bx) - eps <= px <= max(ax, bx) + eps
        and min(ay, by) - eps <= py <= max(ay, by) + eps
        and abs(_cross2(ax, ay, bx, by, px, py)) <= eps
    )


def _segments_properly_intersect(
    a: Sequence[float], b: Sequence[float], c: Sequence[float], d: Sequence[float], eps: float = 1e-9,
) -> bool:
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    cx, cy = float(c[0]), float(c[1])
    dx, dy = float(d[0]), float(d[1])
    d1 = _cross2(ax, ay, bx, by, cx, cy)
    d2 = _cross2(ax, ay, bx, by, dx, dy)
    d3 = _cross2(cx, cy, dx, dy, ax, ay)
    d4 = _cross2(cx, cy, dx, dy, bx, by)
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    )


def is_self_intersecting_polygon(points: Sequence[Sequence[float]]) -> bool:
    n = len(points)
    if n < 4:
        return False
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = points[j], points[(j + 1) % n]
            if _segments_properly_intersect(a, b, c, d):
                return True
    return False


def _point_in_polygon_strict(px: float, py: float, poly: Sequence[Sequence[float]], eps: float = 1e-7) -> bool:
    n = len(poly)
    for i in range(n):
        if _on_segment(float(poly[i][0]), float(poly[i][1]), float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1]), px, py, eps):
            return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(poly[i][0]), float(poly[i][1])
        xj, yj = float(poly[j][0]), float(poly[j][1])
        if (yi > py) != (yj > py):
            x_int = (xj - xi) * (py - yi) / (yj - yi) + xi
            if px < x_int:
                inside = not inside
        j = i
    return inside


def _polygons_overlap_interior(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> bool:
    ax0, ax1 = min(float(p[0]) for p in a), max(float(p[0]) for p in a)
    ay0, ay1 = min(float(p[1]) for p in a), max(float(p[1]) for p in a)
    bx0, bx1 = min(float(p[0]) for p in b), max(float(p[0]) for p in b)
    by0, by1 = min(float(p[1]) for p in b), max(float(p[1]) for p in b)
    if ax1 <= bx0 + 1e-6 or bx1 <= ax0 + 1e-6 or ay1 <= by0 + 1e-6 or by1 <= ay0 + 1e-6:
        return False
    for i in range(len(a)):
        for j in range(len(b)):
            if _segments_properly_intersect(a[i], a[(i + 1) % len(a)], b[j], b[(j + 1) % len(b)]):
                return True
    for px, py in a:
        if _point_in_polygon_strict(float(px), float(py), b):
            return True
    for px, py in b:
        if _point_in_polygon_strict(float(px), float(py), a):
            return True
    # Check centroid fallback for identical overlapping rectangles
    acx = sum(float(p[0]) for p in a) / len(a)
    acy = sum(float(p[1]) for p in a) / len(a)
    if _point_in_polygon_strict(acx, acy, b):
        return True
    return False


def _point_in_tri(px: float, py: float, a: Sequence[float], b: Sequence[float], c: Sequence[float]) -> bool:
    c1 = _cross2(float(a[0]), float(a[1]), float(b[0]), float(b[1]), px, py)
    c2 = _cross2(float(b[0]), float(b[1]), float(c[0]), float(c[1]), px, py)
    c3 = _cross2(float(c[0]), float(c[1]), float(a[0]), float(a[1]), px, py)
    return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9


def triangulate_polygon_2d(points: Sequence[Sequence[float]]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulator supporting arbitrary simple concave polygons."""
    n = len(points)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    signed = _signed_area(points)
    indices = list(range(n)) if signed >= 0 else list(reversed(range(n)))
    triangles: list[tuple[int, int, int]] = []
    guard = 0
    while len(indices) > 3 and guard < n * n + 8:
        guard += 1
        clipped = False
        m = len(indices)
        for i in range(m):
            i0 = indices[(i - 1) % m]
            i1 = indices[i]
            i2 = indices[(i + 1) % m]
            a, b, c = points[i0], points[i1], points[i2]
            if _cross2(float(a[0]), float(a[1]), float(b[0]), float(b[1]), float(c[0]), float(c[1])) <= 1e-9:
                continue
            if any(
                k not in (i0, i1, i2) and _point_in_tri(float(points[k][0]), float(points[k][1]), a, b, c)
                for k in indices
            ):
                continue
            triangles.append((i0, i1, i2))
            del indices[i]
            clipped = True
            break
        if not clipped:
            break
    if len(indices) == 3:
        triangles.append((indices[0], indices[1], indices[2]))
    return triangles


def validate_geometry_filename(filename: str) -> dict[str, Any]:
    name = str(filename or "").strip()
    lower = name.lower()
    for ext in ALLOWED_GEOMETRY_EXTENSIONS:
        if lower.endswith(ext):
            return {"valid": True, "extension": ext, "filename": name}
    return {"valid": False, "error": "unsupported_extension", "allowed": sorted(ALLOWED_GEOMETRY_EXTENSIONS)}


def parse_glb_metadata(raw_bytes: bytes) -> dict[str, Any]:
    """Validate binary GLB v2 header & extract JSON chunk node/mesh/material metadata safely."""
    base = validate_gltf_glb_asset(raw_bytes, fmt="glb")
    if not base.get("valid"):
        return base
    if len(raw_bytes) < 20:
        return {**base, "nodes": [], "mesh_count": 0, "material_count": 0}
    chunk_len, chunk_type = struct.unpack("<II", raw_bytes[12:20])
    if chunk_type != 0x4E4F534A or 20 + chunk_len > len(raw_bytes):
        return {"valid": False, "error": "invalid_glb_json_chunk", "sha256": base["sha256"]}
    try:
        doc = json.loads(raw_bytes[20 : 20 + chunk_len].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"valid": False, "error": "corrupt_glb_json_chunk", "sha256": base["sha256"]}
    if not isinstance(doc, dict) or str(doc.get("asset", {}).get("version", "")) != "2.0":
        return {"valid": False, "error": "unsupported_gltf_asset_version", "sha256": base["sha256"]}
    for key in ("buffers", "images"):
        for item in doc.get(key) or []:
            uri = str(item.get("uri", "")).strip().lower()
            if uri.startswith(("http://", "https://", "javascript:", "file://")):
                return {"valid": False, "error": f"forbidden_external_uri:{key}", "sha256": base["sha256"]}
    nodes = [
        {"index": i, "name": str(n.get("name") or f"node_{i}"), "has_mesh": "mesh" in n}
        for i, n in enumerate((doc.get("nodes") or [])[:512])
    ]
    return {
        **base,
        "nodes": nodes,
        "mesh_count": len(doc.get("meshes") or []),
        "material_count": len(doc.get("materials") or []),
        "texture_count": len(doc.get("images") or []),
    }


def validate_gltf_glb_asset(raw_bytes: bytes, *, fmt: str = "glb") -> dict[str, Any]:
    """Safely validate a GLB (binary glTF 2.0) or glTF JSON payload."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise ValueError("geometry payload must be bytes")
    size = len(raw_bytes)
    if size == 0 or size > MAX_GEOMETRY_BYTES:
        return {"valid": False, "error": "invalid_file_size", "size_bytes": size}
    digest = sha256(raw_bytes).hexdigest()

    if fmt.lower() == "glb":
        if size < 12:
            return {"valid": False, "error": "glb_header_truncated", "size_bytes": size}
        magic, version, length = struct.unpack("<4sII", raw_bytes[:12])
        if magic != b"glTF":
            return {"valid": False, "error": "invalid_glb_magic", "sha256": digest}
        if version != 2:
            return {"valid": False, "error": f"unsupported_gltf_version_{version}", "sha256": digest}
        if length != size:
            return {"valid": False, "error": "glb_length_mismatch", "sha256": digest}
        return {
            "valid": True,
            "format": "glb",
            "gltf_version": 2,
            "size_bytes": size,
            "sha256": digest,
            "photogrammetry_supported": False,
        }

    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"valid": False, "error": "invalid_gltf_json", "sha256": digest}
    if not isinstance(doc, dict) or str(doc.get("asset", {}).get("version", "")) != "2.0":
        return {"valid": False, "error": "unsupported_gltf_asset_version", "sha256": digest}
    for key in ("buffers", "images"):
        for item in doc.get(key) or []:
            uri = str(item.get("uri", "")).strip().lower()
            if uri.startswith(("http://", "https://", "javascript:", "file://")):
                return {"valid": False, "error": f"forbidden_external_uri:{key}", "sha256": digest}
    return {
        "valid": True,
        "format": "gltf",
        "gltf_version": 2,
        "size_bytes": size,
        "sha256": digest,
        "photogrammetry_supported": False,
    }


def _validate_opening(
    opening: dict[str, Any], kind: str, room_id: str, wall_lengths: list[float], ceiling_h: float, errors: list[str],
) -> None:
    width = float(opening.get("width_m", 0.9 if kind == "door" else 1.2))
    height = float(opening.get("height_m", 2.05 if kind == "door" else 1.4))
    sill = float(opening.get("sill_m", 0.0 if kind == "door" else 0.9))
    offset = float(opening.get("offset_m", 0.5))
    wall_idx = opening.get("wall_index")
    if width <= 0.2 or height <= 0.2 or sill < 0 or offset < 0:
        errors.append(f"invalid_{kind}_dimensions:{room_id}")
        return
    if sill + height > ceiling_h + 1e-6:
        errors.append(f"{kind}_exceeds_ceiling:{room_id}")
    if wall_idx is not None and isinstance(wall_idx, int) and 0 <= wall_idx < len(wall_lengths):
        if offset + width > wall_lengths[wall_idx] + 1e-4:
            errors.append(f"{kind}_exceeds_wall:{room_id}:wall_{wall_idx}")


def validate_floor_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Validate arbitrary multi-floor 2D geometry, openings, overlaps, bindings & roof."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(plan, dict):
        return {
            "valid": False, "errors": ["floor_plan_must_be_object"], "warnings": [],
            "rooms": [], "total_area_m2": 0.0, "total_volume_m3": 0.0,
        }
    scale = float(plan.get("scale_m_per_px", 0.02))
    if not isfinite(scale) or scale <= 0:
        errors.append("invalid_scale_m_per_px")
    orientation = float(plan.get("orientation_deg", 0.0))
    if not isfinite(orientation) or not 0.0 <= orientation <= 360.0:
        errors.append("invalid_orientation_deg")

    roof = plan.get("roof")
    if isinstance(roof, dict):
        rtype = str(roof.get("type", "flat")).lower()
        if rtype not in ALLOWED_ROOF_TYPES:
            errors.append(f"invalid_roof_type:{rtype}")

    computed_rooms: list[dict[str, Any]] = []
    total_area = 0.0
    total_vol = 0.0
    seen_ids: set[str] = set()
    prev_elev: float | None = None

    for floor in plan.get("floors") or []:
        fid = str(floor.get("floor_id", "floor_0"))
        ceiling = float(floor.get("ceiling_height_m", 2.7))
        elev = float(floor.get("elevation_m", 0.0))
        if prev_elev is not None and elev < prev_elev - 1e-6:
            errors.append(f"inconsistent_floor_height:{fid}")
        prev_elev = elev
        if not 1.8 <= ceiling <= 8.0:
            errors.append(f"invalid_ceiling_height:{fid}")
            ceiling = 2.7

        floor_polys: list[tuple[str, Sequence[Sequence[float]]]] = []
        for r in floor.get("rooms") or []:
            rid = str(r.get("room_id", ""))
            if not rid or rid in seen_ids:
                errors.append(f"invalid_or_duplicate_room_id:{rid}")
                continue
            seen_ids.add(rid)
            pts = r.get("polygon") or []
            if len(pts) < 3:
                errors.append(f"room_polygon_needs_3_points:{rid}")
                continue
            if is_self_intersecting_polygon(pts):
                errors.append(f"self_intersecting_polygon:{rid}")
                continue
            try:
                area = polygon_area_m2(pts)
                rc = float(r.get("ceiling_height_m", ceiling))
                vol = room_volume_m3(area, rc)
            except ValueError as err:
                errors.append(f"room_geometry_error:{rid}:{err}")
                continue
            wall_t = float(r.get("wall_thickness_m", 0.24))
            if not 0.05 <= wall_t <= 1.5:
                errors.append(f"invalid_wall_thickness:{rid}")

            wall_lengths = [
                hypot(
                    float(pts[(i + 1) % len(pts)][0]) - float(pts[i][0]),
                    float(pts[(i + 1) % len(pts)][1]) - float(pts[i][1]),
                )
                for i in range(len(pts))
            ]
            for d in r.get("doors") or []:
                _validate_opening(d, "door", rid, wall_lengths, rc, errors)
            for w in r.get("windows") or []:
                _validate_opening(w, "window", rid, wall_lengths, rc, errors)

            bindings = dict(r.get("entity_bindings") or {})
            for role, eid in bindings.items():
                if eid and not _ENTITY_ID_RE.fullmatch(str(eid)):
                    errors.append(f"broken_entity_binding:{rid}:{role}")

            for other_id, other_pts in floor_polys:
                if _polygons_overlap_interior(pts, other_pts):
                    errors.append(f"overlapping_rooms:{other_id}:{rid}")
            floor_polys.append((rid, pts))

            total_area += area
            total_vol += vol
            computed_rooms.append({
                "room_id": rid,
                "name": str(r.get("name", rid)),
                "floor_id": fid,
                "area_m2": area,
                "volume_m3": vol,
                "ceiling_height_m": rc,
                "wall_thickness_m": wall_t,
                "material": str(r.get("material", "")),
                "thermal_zone": str(r.get("thermal_zone", "")),
                "entity_bindings": bindings,
                "adjacent_room_ids": list(r.get("adjacent_room_ids") or []),
                "doors_count": len(r.get("doors") or []),
                "windows_count": len(r.get("windows") or []),
            })
        if floor_polys and any(not r.get("adjacent_room_ids") for r in (floor.get("rooms") or [])):
            warnings.append(f"adjacency_optional:{fid}")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "orientation_deg": orientation,
        "scale_m_per_px": scale,
        "rooms": computed_rooms,
        "total_area_m2": round(total_area, 3),
        "total_volume_m3": round(total_vol, 3),
    }


def extrude_floor_plan_to_3d(
    plan: dict[str, Any],
    *,
    topology_flows: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Extrude validated arbitrary/concave 2D polygons & openings into 3D descriptors."""
    check = validate_floor_plan(plan)
    meshes: list[dict[str, Any]] = []
    labels: list[dict[str, Any]] = []
    object_bindings: dict[str, dict[str, Any]] = {}
    min_x = min_z = float("inf")
    max_x = max_z = float("-inf")
    max_y = 0.0

    for fi, floor in enumerate(plan.get("floors") or []):
        fid = str(floor.get("floor_id", f"floor_{fi}"))
        elev = float(floor.get("elevation_m", fi * 3.0))
        ceiling = float(floor.get("ceiling_height_m", 2.7))
        for r in floor.get("rooms") or []:
            pts = r.get("polygon") or []
            if len(pts) < 3:
                continue
            xs = [float(p[0]) for p in pts]
            zs = [float(p[1]) for p in pts]
            x0, x1 = min(xs), max(xs)
            z0, z1 = min(zs), max(zs)
            min_x, max_x = min(min_x, x0), max(max_x, x1)
            min_z, max_z = min(min_z, z0), max(max_z, z1)
            rc = float(r.get("ceiling_height_m", ceiling))
            max_y = max(max_y, elev + rc)
            rid = str(r.get("room_id", "room"))
            cx = sum(xs) / len(xs)
            cz = sum(zs) / len(zs)
            tris = triangulate_polygon_2d(pts)
            area = polygon_area_m2(pts)
            meshes.append({
                "object_id": rid,
                "name": str(r.get("name", rid)),
                "kind": "room",
                "floor_id": fid,
                "floor_index": fi,
                "elevation_m": round(elev, 3),
                "ceiling_height_m": round(rc, 3),
                "wall_thickness_m": round(float(r.get("wall_thickness_m", 0.24)), 3),
                "polygon": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in pts],
                "triangles": [list(t) for t in tris],
                "doors": list(r.get("doors") or []),
                "windows": list(r.get("windows") or []),
                "thermal_zone": str(r.get("thermal_zone", "")),
                "material": str(r.get("material", "")),
                "box": {
                    "x": round((x0 + x1) * 0.5, 3),
                    "y": round(elev + rc * 0.5, 3),
                    "z": round((z0 + z1) * 0.5, 3),
                    "w": round(max(0.5, x1 - x0), 3),
                    "h": round(rc, 3),
                    "d": round(max(0.5, z1 - z0), 3),
                },
                "area_m2": area,
                "volume_m3": round(area * rc, 3),
                "entity_bindings": dict(r.get("entity_bindings") or {}),
            })
            labels.append({
                "object_id": rid, "text": str(r.get("name", rid)),
                "pos": [round(cx, 3), round(elev + rc + 0.3, 3), round(cz, 3)], "floor_index": fi,
            })
            object_bindings[rid] = {
                "kind": "room", "name": str(r.get("name", rid)),
                "entity_bindings": dict(r.get("entity_bindings") or {}),
            }

        for eq in floor.get("equipment") or []:
            eid = str(eq.get("id", "eq"))
            ex = float(eq.get("x", 0.0))
            ez = float(eq.get("y", 0.0))
            min_x, max_x = min(min_x, ex - 0.5), max(max_x, ex + 0.5)
            min_z, max_z = min(min_z, ez - 0.5), max(max_z, ez + 0.5)
            meshes.append({
                "object_id": eid,
                "name": str(eq.get("name", eid)),
                "kind": str(eq.get("category", "equipment")),
                "floor_id": fid,
                "floor_index": fi,
                "box": {"x": round(ex, 3), "y": round(elev + 0.65, 3), "z": round(ez, 3), "w": 0.85, "h": 1.3, "d": 0.75},
                "entity_bindings": dict(eq.get("entity_bindings") or {}),
            })
            labels.append({
                "object_id": eid, "text": str(eq.get("name", eid)),
                "pos": [round(ex, 3), round(elev + 1.55, 3), round(ez, 3)], "floor_index": fi,
            })
            object_bindings[eid] = {
                "kind": str(eq.get("category", "equipment")), "name": str(eq.get("name", eid)),
                "entity_bindings": dict(eq.get("entity_bindings") or {}),
            }

    if min_x == float("inf"):
        min_x = min_z = 0.0
        max_x = max_z = 1.0
    roof_cfg = dict(plan.get("roof") or {"type": "flat", "pitch_deg": 0.0})
    return {
        "schema_version": 2,
        "valid": check["valid"],
        "errors": check["errors"],
        "source": "extruded_2d_floor_plan",
        "supports_concave_polygons": True,
        "supports_wall_openings": True,
        "photogrammetry_supported": False,
        "roof": roof_cfg,
        "meshes": meshes,
        "labels": labels,
        "object_bindings": object_bindings,
        "topology_flows": list(topology_flows),
        "bounds": {"min": [round(min_x, 3), 0.0, round(min_z, 3)], "max": [round(max_x, 3), round(max_y, 3), round(max_z, 3)]},
        "total_area_m2": check["total_area_m2"],
        "total_volume_m3": check["total_volume_m3"],
    }


def build_room_intelligence(
    room_id: str,
    plan: dict[str, Any] | None,
    telemetry_by_room: dict[str, dict[str, Any]],
    *,
    outdoor_temp_c: float | None = None,
) -> dict[str, Any]:
    """Assemble honest room metrics & adjacent thermal deltas without fabricating sensors."""
    geom = None
    has_geometry = False
    if isinstance(plan, dict) and plan.get("floors"):
        val = validate_floor_plan(plan)
        geom = next((r for r in val["rooms"] if r["room_id"] == room_id), None)
        has_geometry = geom is not None

    metrics = dict(telemetry_by_room.get(room_id) or {})
    temp = metrics.get("temp_c")
    adjacent_links: list[dict[str, Any]] = []
    if geom:
        for adj_id in geom.get("adjacent_room_ids") or []:
            adj_t = (telemetry_by_room.get(adj_id) or {}).get("temp_c")
            delta = round(float(temp) - float(adj_t), 2) if (temp is not None and adj_t is not None) else None
            adjacent_links.append({
                "room_id": adj_id,
                "temp_c": adj_t,
                "delta_t_k": delta,
                "state": "measured" if delta is not None else "unavailable",
            })
    outdoor_delta = round(float(temp) - float(outdoor_temp_c), 2) if (temp is not None and outdoor_temp_c is not None) else None
    missing = [k for k in ("temp_c", "humidity_pct", "co2_ppm", "occupancy") if metrics.get(k) is None]
    return {
        "room_id": room_id,
        "has_geometry": has_geometry,
        "schematic_fallback": not has_geometry,
        "geometry": geom,
        "metrics": {
            "temp_c": temp,
            "humidity_pct": metrics.get("humidity_pct"),
            "co2_ppm": metrics.get("co2_ppm"),
            "occupancy": metrics.get("occupancy"),
            "lighting_pct": metrics.get("lighting_pct"),
            "ventilation_m3_h": metrics.get("ventilation_m3_h"),
            "heating_active": metrics.get("heating_active"),
        },
        "adjacent_links": adjacent_links,
        "outdoor_temp_c": outdoor_temp_c,
        "outdoor_delta_t_k": outdoor_delta,
        "missing_sensors": missing,
        "autonomy_level": "l0",
        "physical_control_supported": False,
    }


def build_default_floor_plan_model(building_name: str = "Home") -> dict[str, Any]:
    """Return an empty optional 2D floor plan schema (zero fabricated measurements)."""
    return {
        "schema_version": 2,
        "optional": True,
        "photogrammetry_supported": False,
        "scale_m_per_px": 0.02,
        "orientation_deg": 0.0,
        "building_name": building_name,
        "roof": {"type": "gable", "pitch_deg": 28.0},
        "floors": [],
        "walls": [],
        "windows": [],
        "doors": [],
        "equipment": [],
    }
