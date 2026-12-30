"""Automatic HA source discovery (Energy panel + HA labels) & duplicate detection.

Zero hardcoded equipment models or entity IDs. Prevents double-counting across
duplicate/mirror meters whose hourly profiles match within ``threshold_pct``.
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

ROLE_ORDER = ("import", "export", "pv", "battery_charge", "battery_discharge")


@dataclass(frozen=True, slots=True)
class SourceCandidate:
    entity_id: str
    role: str
    provenance: str  # "ha_energy_panel" | "ha_label"
    label_name: str | None = None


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "role": self.role,
            "provenance": self.provenance,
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
    sources = prefs.get("energy_sources")
    if not isinstance(sources, list):
        return []
    found: list[SourceCandidate] = []
    seen: set[tuple[str, str]] = set()

    def add(entity_id: object, role: str) -> None:
        if not isinstance(entity_id, str):
            return
        eid = entity_id.strip()
        if not eid or (role, eid) in seen:
            return
        seen.add((role, eid))
        found.append(SourceCandidate(entity_id=eid, role=role, provenance="ha_energy_panel"))

    for item in sources:
        if not isinstance(item, Mapping):
            continue
        kind = str(item.get("type", "")).strip().lower()
        if kind == "grid":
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
                ))
            else:
                primaries.append(cand)
                resolved.append(ResolvedSource(
                    entity_id=cand.entity_id,
                    role=role,
                    provenance=cand.provenance,
                    excluded_duplicate=False,
                    completeness_ratio=comp,
                ))
    return resolved
