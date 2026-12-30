"""Automatic HA source discovery (Energy panel + HA labels) & duplicate detection.

Zero hardcoded equipment models or entity IDs. Prevents double-counting across
duplicate/mirror meters whose hourly profiles match within ``threshold_pct``.
Builds a lightweight non-3D energy topology without fabricating unconfigured assets.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Any

# Canonical Home Assistant label names mapped to MVP roles.
LABEL_ROLE_MAP: dict[str, str] = {
    "effihavex import": "import",
    "effihavex eksport": "export",
    "effihavex export": "export",
    "effihavex pv": "pv",
}

ROLE_ORDER = ("import", "export", "pv", "battery_charge", "battery_discharge", "device", "home_load")
_STATUS_RANK = {"error": 3, "fault": 3, "warning": 2, "degraded": 2, "ok": 1, "healthy": 1}


@dataclass(frozen=True, slots=True)
class SourceCandidate:
    entity_id: str
    role: str
    provenance: str  # "ha_energy_panel" | "ha_label" | "ha_entity_registry"
    label_name: str | None = None
    device_name: str | None = None
    unavailable: bool = False


@dataclass(frozen=True, slots=True)
class ResolvedSource:
    entity_id: str
    role: str
    provenance: str
    excluded_duplicate: bool = False
    duplicate_of: str | None = None
    profile_diff_pct: float | None = None
    correlation: float | None = None
    completeness_ratio: float = 0.0
    device_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "role": self.role,
            "provenance": self.provenance,
            "device_name": self.device_name,
            "excluded_duplicate": self.excluded_duplicate,
            "duplicate_of": self.duplicate_of,
            "profile_diff_pct": self.profile_diff_pct,
            "correlation": self.correlation,
            "completeness_ratio": round(self.completeness_ratio, 4),
        }


def _norm_label(name: str) -> str:
    return " ".join(name.strip().lower().split())


def parse_energy_prefs(prefs: Mapping[str, Any] | None) -> list[SourceCandidate]:
    """Parse Home Assistant ``energy/get_prefs`` response into role candidates."""
    if not isinstance(prefs, Mapping):
        return []
    found: list[SourceCandidate] = []
    seen: set[tuple[str, str]] = set()

    def add(entity_id: object, role: str, device_name: str | None = None) -> None:
        if not isinstance(entity_id, str):
            return
        eid = entity_id.strip()
        if not eid or (role, eid) in seen:
            return
        seen.add((role, eid))
        clean_name = device_name.strip() if isinstance(device_name, str) and device_name.strip() else None
        found.append(SourceCandidate(
            entity_id=eid, role=role, provenance="ha_energy_panel", device_name=clean_name,
        ))

    sources = prefs.get("energy_sources")
    if isinstance(sources, list):
        for item in sources:
            if not isinstance(item, Mapping):
                continue
            kind = str(item.get("type", "")).strip().lower()
            if kind == "grid":
                # Unified grid connections and pre-migration flow lists.
                add(item.get("stat_energy_from"), "import")
                add(item.get("stat_energy_to"), "export")
                for flow in item.get("flow_from") or ():
                    if isinstance(flow, Mapping):
                        add(flow.get("stat_energy_from"), "import")
                for flow in item.get("flow_to") or ():
                    if isinstance(flow, Mapping):
                        add(flow.get("stat_energy_to"), "export")
            elif kind == "solar":
                add(item.get("stat_energy_from"), "pv")
            elif kind == "battery":
                add(item.get("stat_energy_from"), "battery_discharge")
                add(item.get("stat_energy_to"), "battery_charge")

    devices = prefs.get("device_consumption")
    if isinstance(devices, list):
        for dev in devices:
            if not isinstance(dev, Mapping):
                continue
            raw_name = dev.get("name")
            add(dev.get("stat_consumption"), "device", raw_name if isinstance(raw_name, str) else None)

    return found


def discover_labeled_entities(
    labels: Sequence[Mapping[str, Any]] | None,
    entity_registry: Sequence[Mapping[str, Any]] | None,
) -> list[SourceCandidate]:
    """Resolve HA labels (``EffiHavex import`` / ``eksport`` / ``PV``) to entities."""
    if not labels or not entity_registry:
        return []
    label_id_to_role: dict[str, tuple[str, str]] = {}
    for lbl in labels:
        if not isinstance(lbl, Mapping):
            continue
        lbl_id = str(lbl.get("label_id", "")).strip()
        lbl_name = str(lbl.get("name", "")).strip()
        role = LABEL_ROLE_MAP.get(_norm_label(lbl_name))
        if lbl_id and role:
            label_id_to_role[lbl_id] = (role, lbl_name)

    found: list[SourceCandidate] = []
    seen: set[tuple[str, str]] = set()
    for ent in entity_registry:
        if not isinstance(ent, Mapping):
            continue
        eid = str(ent.get("entity_id", "")).strip()
        ent_labels = ent.get("labels") or ()
        if not eid or not isinstance(ent_labels, (list, tuple, set)):
            continue
        for lbl_ref in ent_labels:
            ref_str = str(lbl_ref).strip()
            match = label_id_to_role.get(ref_str)
            if match is None:
                direct_role = LABEL_ROLE_MAP.get(_norm_label(ref_str))
                if direct_role:
                    match = (direct_role, ref_str)
            if match is not None:
                role, lbl_name = match
                if (role, eid) not in seen:
                    seen.add((role, eid))
                    found.append(SourceCandidate(
                        entity_id=eid, role=role, provenance="ha_label", label_name=lbl_name,
                    ))
    return found


def merge_discovered_sources(
    energy_sources: Sequence[SourceCandidate],
    labeled_sources: Sequence[SourceCandidate],
) -> list[SourceCandidate]:
    """Merge Energy Panel and HA-label candidates without duplicating (role, entity_id)."""
    by_key: dict[tuple[str, str], SourceCandidate] = {}
    # Energy panel provenance takes precedence when both match the same entity.
    for cand in energy_sources:
        by_key[(cand.role, cand.entity_id)] = cand
    for cand in labeled_sources:
        by_key.setdefault((cand.role, cand.entity_id), cand)
    return sorted(
        by_key.values(),
        key=lambda c: (ROLE_ORDER.index(c.role) if c.role in ROLE_ORDER else 99, c.entity_id),
    )


def statistic_unit(eid: str, meta: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    """Validate metadata for both unassigned and active energy counters."""
    if not isinstance(meta, Mapping):
        return None, "unknown_unit"
    stored = meta.get("statistics_unit_of_measurement", meta.get("unit_of_measurement"))
    unit = meta.get("display_unit_of_measurement", stored)
    if stored not in ("Wh", "kWh") or unit not in ("Wh", "kWh"):
        return unit if isinstance(unit, str) else None, "unknown_unit"
    if (meta.get("statistic_id", eid) != eid or meta.get("has_sum", True) is not True
            or meta.get("unit_class") not in (None, "energy")):
        return unit, "incompatible_statistic"
    return unit, None


def normalize_statistics(
    candidates: Sequence[SourceCandidate],
    raw: Mapping[str, Sequence[Mapping[str, Any]]],
    metadata: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str | None], dict[str, str]]:
    """Return kWh rows, original row units and blocking errors, keyed by statistic.

    Without a units override, Recorder returns values in its *display* unit.
    The storage unit can differ. An entity name or registry label proves neither.
    """
    roles: dict[str, set[str]] = {}
    for candidate in candidates:
        roles.setdefault(candidate.entity_id, set()).add(candidate.role)
    rows: dict[str, list[dict[str, Any]]] = {}
    units: dict[str, str | None] = {}
    issues: dict[str, str] = {}
    unavailable = {c.entity_id for c in candidates if c.unavailable}
    for eid, assigned in roles.items():
        rows[eid] = []
        unit, issue = statistic_unit(eid, metadata.get(eid))
        units[eid] = unit
        if len(assigned) != 1 or not assigned.issubset(ROLE_ORDER):
            issues[eid] = "role_conflict"
        elif eid in unavailable:
            issues[eid] = "unavailable"
        elif issue:
            issues[eid] = issue
        if eid in issues:
            continue
        divisor = 1000 if unit == "Wh" else 1
        for raw_row in raw.get(eid, ()):
            if not isinstance(raw_row, Mapping):
                continue
            row = dict(raw_row)
            for key in ("sum", "state"):
                if key not in row:
                    continue
                v = row[key]
                row[key] = v / divisor if type(v) in (float, int) and isfinite(v) else None
            rows[eid].append(row)
    return rows, units, issues


def select_meter_sources(
    resolved: Sequence[ResolvedSource],
    issues: Mapping[str, str],
    selection: Mapping[str, str | None] | None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Use one unambiguous grid boundary. A saved choice never silently falls back."""
    chosen: dict[str, str] = {}
    errors: dict[str, str] = {}
    for role in ROLE_ORDER:
        matches = [s for s in resolved if s.role == role]
        grid = role in ("import", "export")
        if grid and selection is not None:
            eid = selection.get(role)
            if role == "export" and eid is None:
                continue
            if role == "export" and eid == selection.get("import"):
                errors[role] = "role_conflict"
                continue
            source = next((s for s in matches if s.entity_id == eid), None)
            if source is None:
                errors[role] = "selection_missing"
                continue
            if source.excluded_duplicate:
                errors[role] = "duplicate"
                continue
        else:
            unique = [s for s in matches if not s.excluded_duplicate]
            if len(unique) != 1:
                if grid and matches:
                    errors[role] = "selection_required"
                elif role == "import":
                    errors[role] = "no_import_source"
                continue
            source = unique[0]
        if source.entity_id in issues:
            if grid:
                errors[role] = issues[source.entity_id]
            continue
        chosen[role] = source.entity_id
    return chosen, errors


def duplicate_guard_ready(
    resolved: Sequence[ResolvedSource],
    issues: Mapping[str, str],
    primary_sources: Mapping[str, str],
    selection_issues: Mapping[str, str],
) -> bool:
    """Every selected meter and every mirror link must resolve to a primary."""
    if "import" not in primary_sources or selection_issues:
        return False
    if len(set(primary_sources.values())) != len(primary_sources):
        return False
    valid = {(s.role, s.entity_id) for s in resolved
             if not s.excluded_duplicate and s.entity_id not in issues}
    return all(pair in valid for pair in primary_sources.items()) and all(
        s.duplicate_of != s.entity_id and (s.role, s.duplicate_of) in valid
        for s in resolved if s.excluded_duplicate
    )


def _profile_similarity(
    a: Mapping[int, float | None],
    b: Mapping[int, float | None],
    *,
    min_overlap: int = 24,
) -> tuple[float, float] | None:
    """Return ``(relative_diff_pct, pearson_r)`` over overlapping finite hours."""
    pairs: list[tuple[float, float]] = []
    for k, va in a.items():
        vb = b.get(k)
        if va is None or vb is None:
            continue
        if not (isfinite(va) and isfinite(vb)):
            continue
        pairs.append((float(va), float(vb)))
    if len(pairs) < min_overlap:
        return None
    abs_diff = sum(abs(x - y) for x, y in pairs)
    scale = sum(max(abs(x), abs(y)) for x, y in pairs)
    if scale <= 1e-9:
        return (0.0, 1.0)
    diff_pct = (abs_diff / scale) * 100.0
    mx = sum(x for x, _ in pairs) / len(pairs)
    my = sum(y for _, y in pairs) / len(pairs)
    num = sum((x - mx) * (y - my) for x, y in pairs)
    dx = sqrt(sum((x - mx) ** 2 for x, _ in pairs))
    dy = sqrt(sum((y - my) ** 2 for _, y in pairs))
    if dx <= 1e-12 or dy <= 1e-12:
        corr = 1.0 if diff_pct <= 0.1 else 0.0
    else:
        corr = num / (dx * dy)
    return (round(diff_pct, 4), round(corr, 6))


def detect_duplicate_sources(
    candidates: Sequence[SourceCandidate],
    hourly_deltas_by_entity: Mapping[str, Mapping[int, float | None]],
    *,
    threshold_pct: float = 1.5,
    min_correlation: float = 0.99,
    min_overlap_hours: int = 24,
) -> list[ResolvedSource]:
    """Identify near-identical meter profiles inside each role and exclude duplicates."""
    grouped: dict[str, list[SourceCandidate]] = {}
    for cand in candidates:
        grouped.setdefault(cand.role, []).append(cand)

    resolved: list[ResolvedSource] = []
    for role in sorted(grouped, key=lambda r: ROLE_ORDER.index(r) if r in ROLE_ORDER else 99):
        group = grouped[role]

        def _completeness(eid: str) -> float:
            series = hourly_deltas_by_entity.get(eid, {})
            if not series:
                return 0.0
            valid = sum(1 for v in series.values() if v is not None and isfinite(v))
            return valid / len(series)

        # Deterministic primary priority: HA Energy Panel > completeness > entity_id.
        ordered = sorted(
            group,
            key=lambda c: (
                0 if c.provenance == "ha_energy_panel" else 1,
                -_completeness(c.entity_id),
                c.entity_id,
            ),
        )
        primaries: list[SourceCandidate] = []
        for cand in ordered:
            series = hourly_deltas_by_entity.get(cand.entity_id, {})
            comp = _completeness(cand.entity_id)
            matched_primary: SourceCandidate | None = None
            matched_stats: tuple[float, float] | None = None
            for prim in primaries:
                sim = _profile_similarity(
                    hourly_deltas_by_entity.get(prim.entity_id, {}),
                    series,
                    min_overlap=min_overlap_hours,
                )
                if sim is not None and sim[0] <= threshold_pct and sim[1] >= min_correlation:
                    matched_primary = prim
                    matched_stats = sim
                    break
            if matched_primary is not None and matched_stats is not None:
                resolved.append(ResolvedSource(
                    entity_id=cand.entity_id,
                    role=role,
                    provenance=cand.provenance,
                    excluded_duplicate=True,
                    duplicate_of=matched_primary.entity_id,
                    profile_diff_pct=round(matched_stats[0], 2),
                    correlation=round(matched_stats[1], 4),
                    completeness_ratio=comp,
                    device_name=cand.device_name,
                ))
            else:
                primaries.append(cand)
                resolved.append(ResolvedSource(
                    entity_id=cand.entity_id,
                    role=role,
                    provenance=cand.provenance,
                    excluded_duplicate=False,
                    completeness_ratio=comp,
                    device_name=cand.device_name,
                ))
    return resolved


def _worst_status_code(entities: Sequence[Mapping[str, Any]]) -> str:
    if not entities:
        return "unconfigured"
    best_rank = 0
    for ent in entities:
        code = str(ent.get("status_code") or ent.get("status") or "ok")
        best_rank = max(best_rank, _STATUS_RANK.get(code, 1))
    if best_rank >= 3:
        return "error"
    if best_rank == 2:
        return "warning"
    return "ok"


def build_energy_topology(
    resolved_sources: Sequence[ResolvedSource],
    quality_by_eid: Mapping[str, Any],
    duplicate_pairs: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build lightweight language-neutral energy topology (strictly honest, non-3D)."""
    active = [s for s in resolved_sources if not s.excluded_duplicate]

    def _entry(src: ResolvedSource) -> dict[str, Any]:
        q = quality_by_eid.get(src.entity_id)
        q_dict = q.to_dict() if hasattr(q, "to_dict") else (dict(q) if isinstance(q, Mapping) else {})
        return {
            "entity_id": src.entity_id,
            "role": src.role,
            "device_name": src.device_name,
            "provenance": src.provenance,
            "status": q_dict.get("status", "unknown"),
            "status_code": q_dict.get("status_code", "ok"),
            "effective_completeness_pct": q_dict.get("effective_completeness_pct"),
            "real_gap_hours": q_dict.get("real_gap_hours", 0),
            "natural_night_sleep_hours": q_dict.get("natural_night_sleep_hours", 0),
            "counter_drop_count": q_dict.get("counter_drop_count", 0),
        }

    imp_ents = [_entry(s) for s in active if s.role == "import"]
    exp_ents = [_entry(s) for s in active if s.role == "export"]
    pv_ents = [_entry(s) for s in active if s.role == "pv"]
    bat_ents = [_entry(s) for s in active if s.role in ("battery_charge", "battery_discharge")]
    dev_ents = [_entry(s) for s in active if s.role == "device"]
    home_ents = [_entry(s) for s in active if s.role == "home_load"]

    has_home = bool(imp_ents or pv_ents or home_ents)
    nodes = [
        {
            "id": "grid_import",
            "role": "import",
            "configured": bool(imp_ents),
            "status_code": _worst_status_code(imp_ents),
            "entities": imp_ents,
        },
        {
            "id": "pv",
            "role": "pv",
            "configured": bool(pv_ents),
            "status_code": _worst_status_code(pv_ents),
            "entities": pv_ents,
        },
        {
            "id": "battery",
            "role": "battery",
            "configured": bool(bat_ents),
            "status_code": _worst_status_code(bat_ents),
            "entities": bat_ents,
        },
        {
            "id": "home",
            "role": "home",
            "configured": has_home,
            "status_code": _worst_status_code(home_ents or imp_ents + pv_ents),
            "entities": home_ents,
        },
        {
            "id": "grid_export",
            "role": "export",
            "configured": bool(exp_ents),
            "status_code": _worst_status_code(exp_ents),
            "entities": exp_ents,
        },
        {
            "id": "devices",
            "role": "device",
            "configured": bool(dev_ents),
            "status_code": _worst_status_code(dev_ents),
            "entities": dev_ents,
        },
    ]

    node_configured = {n["id"]: bool(n["configured"]) for n in nodes}
    edges = [
        {"from": "grid_import", "to": "home", "flow_type": "grid_import", "active": node_configured["grid_import"] and node_configured["home"]},
        {"from": "pv", "to": "home", "flow_type": "solar_self_use", "active": node_configured["pv"] and node_configured["home"]},
        {"from": "pv", "to": "grid_export", "flow_type": "grid_export", "active": node_configured["pv"] and node_configured["grid_export"]},
        {"from": "pv", "to": "battery", "flow_type": "battery_charge", "active": node_configured["pv"] and node_configured["battery"]},
        {"from": "battery", "to": "home", "flow_type": "battery_discharge", "active": node_configured["battery"] and node_configured["home"]},
        {"from": "home", "to": "devices", "flow_type": "device_consumption", "active": node_configured["home"] and node_configured["devices"]},
    ]

    configured_roles = sorted({n["role"] for n in nodes if n["configured"] and n["role"] != "home"})
    unconfigured_optional_roles = [
        role for role in ("export", "pv", "battery", "device") if role not in configured_roles
    ]

    return {
        "nodes": nodes,
        "edges": edges,
        "duplicates_excluded": list(duplicate_pairs),
        "configured_roles": configured_roles,
        "unconfigured_optional_roles": unconfigured_optional_roles,
    }
