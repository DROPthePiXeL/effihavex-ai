"""Local read-only home model. Registry suggestions never activate themselves."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .source_discovery import ROLE_ORDER, SourceCandidate, merge_discovered_sources, statistic_unit
from .supervisor_client import HaDataSource, SupervisorApiError


_GRID = ("import", "export")
_HOME = ("pv", "battery_charge", "battery_discharge", "home_load", "device")
_KINDS = ("heat_pump", "ev", "appliance", "lighting", "heating", "cooling", "water_heater", "other")
_MAX_PROBES = 128


def _label(value: Any, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str) or len(value) > limit or any(not c.isprintable() for c in value):
        raise ValueError("Invalid local label")
    if required and not value.strip():
        raise ValueError("Missing local label")
    return value.strip()


def eligible(candidate: dict, role: str) -> bool:
    return (role in candidate["roles"] and candidate["unit"] in ("Wh", "kWh")
            and not candidate["issue"] and not candidate["duplicate_of"])


def validate_home(value: dict, latest: dict | None) -> dict:
    """Keep only user labels, room membership and explicit measurement roles."""
    confirmed = value.get("ac_boundary_confirmed", False)
    if type(confirmed) is not bool or set(value) - {"ac_boundary_confirmed"} != {"name", "rooms", "bindings"}:
        raise ValueError("Invalid model")
    if not isinstance(value["rooms"], list) or len(value["rooms"]) > 32:
        raise ValueError("Invalid rooms")
    rooms = [_label(room, 64) for room in value["rooms"]]
    if len(set(room.casefold() for room in rooms)) != len(rooms):
        raise ValueError("Duplicate room")
    if not isinstance(value["bindings"], list) or len(value["bindings"]) > 64:
        raise ValueError("Invalid bindings")
    catalog = {c["entity_id"]: c for c in (latest or {}).get("home_candidates", [])}
    assigned: set[str] = set()
    singletons: set[str] = set()
    bindings = []
    for item in value["bindings"]:
        if not isinstance(item, dict) or set(item) - {"entity_id", "name", "room", "kind", "role"}:
            raise ValueError("Invalid binding")
        role = item.get("role")
        eid = _label(item.get("entity_id"), 255)
        if role not in _HOME or eid in assigned or eid not in catalog or not eligible(catalog[eid], role):
            raise ValueError("Unavailable or incompatible counter")
        if role in singletons:
            raise ValueError("Ambiguous measurement")
        if role not in ("pv", "device"):
            singletons.add(role)
        assigned.add(eid)
        name = _label(item.get("name", ""), 80, required=role == "device")
        kind = item.get("kind", "other")
        room = _label(item.get("room", ""), 64, required=False)
        if kind not in _KINDS or (role != "device" and kind != "other") or (room and room not in rooms):
            raise ValueError("Invalid type or room")
        bindings.append({"role": role, "entity_id": eid, "name": name, "kind": kind, "room": room})
    return {"name": _label(value["name"], 80), "rooms": rooms, "bindings": bindings,
            "ac_boundary_confirmed": confirmed}


def discover_home(
    source: HaDataSource,
    candidates: list[SourceCandidate],
    entity_registry: list[dict],
    home: dict | None,
    selection: dict | None,
) -> tuple[list[SourceCandidate], dict[str, dict]]:
    """Scan only metadata for additional counters. Fetch history only after assignment."""
    bindings = {b["entity_id"]: b for b in (home or {}).get("bindings", [])}
    meters = {eid: role for role, eid in (selection or {}).items() if eid}
    pinned = {c.entity_id for c in candidates}
    requested = pinned | meters.keys() | bindings.keys()
    priority, other = [], []
    registry = {}
    for row in entity_registry:
        if not isinstance(row, dict):
            continue
        eid = row.get("entity_id")
        if not isinstance(eid, str) or not eid.startswith("sensor.") or len(eid) > 255:
            continue
        if eid not in requested:
            device_class = row.get("device_class") or row.get("original_device_class")
            if device_class and device_class != "energy":
                continue
            group = priority if device_class == "energy" or row.get("unit_of_measurement") in ("Wh", "kWh") else other
            if len(group) >= _MAX_PROBES:
                continue
            group.append(eid)
        registry[eid] = row

    extras = (priority + other)[:_MAX_PROBES]
    metadata = {}
    if extras and hasattr(source, "get_statistics_metadata"):
        try:
            metadata = source.get_statistics_metadata(extras)
        except SupervisorApiError:
            # Optional discovery cannot invalidate independent, active meter readings.
            pass
    available = {}
    for eid in sorted(requested | set(extras)):
        row = registry.get(eid, {})
        unit, issue = statistic_unit(eid, metadata.get(eid))
        if eid not in requested and eid not in priority and issue:
            continue
        if eid not in pinned and not row:
            issue = "selection_missing"
        elif row.get("disabled_by"):
            issue = "unavailable"
        elif eid in requested:
            issue = None  # active counters are checked with their actual data below
        roles = _HOME if eid in bindings else _GRID if eid in meters else ROLE_ORDER
        available[eid] = {
            "entity_id": eid, "name": str(row.get("name") or row.get("original_name") or eid)[:120],
            "roles": list(roles) if not issue else [], "unit": unit, "issue": issue,
            "state": "unavailable" if issue else "unchecked", "duplicate_of": None,
            "provenance": "ha_entity_registry",
        }

    # Keep contradictory assignments together so role validation blocks both.
    custom = []
    for eid in sorted(meters.keys() | bindings.keys()):
        if eid not in pinned and eid not in registry:
            continue
        binding = bindings.get(eid, {})
        role = binding.get("role") or meters[eid]
        custom.append(SourceCandidate(eid, role, "ha_entity_registry", device_name=binding.get("name")))
    active = merge_discovered_sources(candidates, custom)
    active = [replace(c, unavailable=True) if registry.get(c.entity_id, {}).get("disabled_by") else c
              for c in active]
    return active, available


def resolve_home(registry: dict[str, dict], sources_payload: list[dict], home: dict | None) -> tuple[list[dict], dict]:
    """Revalidate bindings after changes to registry, units, roles or mirror groups."""
    for source in sources_payload:
        entry = registry[source["entity_id"]]
        issue = source.get("issue")
        if source.get("excluded_duplicate"):
            issue = "duplicate"
        elif not issue and source["state"] == "unavailable":
            issue = "unavailable"
        if source["provenance"] != "ha_entity_registry":
            entry["roles"] = [source["role"]]
            entry["provenance"] = source["provenance"]
        if issue:
            entry["roles"] = []
        entry.update(unit=source["unit"], state=source["state"], issue=issue, duplicate_of=source.get("duplicate_of"))
    model = home or {"name": "", "rooms": [], "bindings": []}
    bindings = []
    for binding in model["bindings"]:
        entry = registry[binding["entity_id"]]
        issue = entry["issue"] or ("role_conflict" if binding["role"] not in entry["roles"] else None)
        bindings.append({**binding, "unit": entry["unit"], "state": entry["state"], "issue": issue})
    return list(registry.values()), {**model, "bindings": bindings, "configured": home is not None}
