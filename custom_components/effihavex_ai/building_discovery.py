"""Unified read-only Home Assistant discovery adapter over ehx_core.building_discovery_core."""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import islice
from typing import Any

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

try:
    from homeassistant.helpers import floor_registry as fr
except ImportError:  # pragma: no cover - older HA compatibility
    fr = None  # type: ignore[assignment]

from .const import DOMAIN
from .ehx_core.building_discovery_core import (
    DiscoveredEntitySnapshot,
    DiscoveredFloor,
    DiscoveredHaDevice,
    DiscoveredRoom,
    run_building_discovery,
)

_MAX_ENTITIES = 2048
_SUPPORTED_DOMAINS = frozenset({
    "sensor", "climate", "water_heater", "light", "switch", "number", "binary_sensor", "weather", "fan",
})


def _freshness_s(state: Any, now: datetime) -> float | None:
    if state is None:
        return None
    ts = getattr(state, "last_updated", None) or getattr(state, "last_changed", None)
    if ts is None:
        return None
    try:
        delta = (now - ts).total_seconds()
        return round(max(0.0, delta), 1)
    except (TypeError, ValueError):
        return None


def discover_building_installations(hass: HomeAssistant, *, building_id: str = "home") -> dict[str, Any]:
    """Scan HA registries AND live states (supporting virtual/template/YAML entities)."""
    entities_reg = er.async_get(hass)
    devices_reg = dr.async_get(hass)
    areas_reg = ar.async_get(hass)
    now = datetime.now(UTC)

    floors: list[DiscoveredFloor] = []
    if fr is not None:
        try:
            floors_reg = fr.async_get(hass)
            for fl in floors_reg.async_list_floors():
                floors.append(DiscoveredFloor(
                    ha_floor_id=fl.floor_id,
                    name=fl.name,
                    level=fl.level if fl.level is not None else 0,
                ))
        except (AttributeError, TypeError):
            pass

    rooms = [
        DiscoveredRoom(
            ha_area_id=area.id,
            name=area.name,
            ha_floor_id=getattr(area, "floor_id", None),
        )
        for area in areas_reg.async_list_areas()
    ]

    ha_devices: list[DiscoveredHaDevice] = [
        DiscoveredHaDevice(
            ha_device_id=dev.id,
            name=str(dev.name_by_user or dev.name or dev.id)[:100],
            manufacturer=dev.manufacturer,
            model=dev.model,
            ha_area_id=dev.area_id,
        )
        for dev in islice(devices_reg.devices.values(), _MAX_ENTITIES)
    ]

    snapshots: list[DiscoveredEntitySnapshot] = []
    seen_ids: set[str] = set()

    for entry in islice(entities_reg.entities.values(), _MAX_ENTITIES):
        if entry.domain not in _SUPPORTED_DOMAINS or entry.platform == DOMAIN:
            continue
        seen_ids.add(entry.entity_id)
        if entry.disabled:
            continue
        state = hass.states.get(entry.entity_id)
        attrs = dict(state.attributes) if state is not None else {}
        unit = str(attrs.get(ATTR_UNIT_OF_MEASUREMENT) or entry.unit_of_measurement or "")
        dclass = str(attrs.get(ATTR_DEVICE_CLASS) or entry.device_class or entry.original_device_class or "").lower()
        sclass = str(attrs.get("state_class") or "")
        ecat = str(getattr(entry, "entity_category", "") or "")
        name = str(entry.name or entry.original_name or (state.name if state else entry.entity_id))[:120]
        dev = devices_reg.async_get(entry.device_id) if entry.device_id else None
        area_id = entry.area_id or (dev.area_id if dev else None)
        snapshots.append(DiscoveredEntitySnapshot(
            entity_id=entry.entity_id,
            domain=entry.domain,
            name=name,
            state=state.state if state is not None else None,
            unit=unit,
            device_class=dclass,
            state_class=sclass,
            entity_category=ecat,
            manufacturer=dev.manufacturer if dev else None,
            model=dev.model if dev else None,
            ha_device_id=entry.device_id,
            ha_area_id=area_id,
            supported_features=int(attrs.get("supported_features") or 0),
            attributes=attrs,
            is_virtual_or_unregistered=False,
            freshness_seconds=_freshness_s(state, now),
        ))

    # Also capture virtual/template/YAML entities that exist only in hass.states.
    for state in islice(hass.states.async_all(), _MAX_ENTITIES):
        eid = state.entity_id
        if eid in seen_ids:
            continue
        domain = eid.partition(".")[0]
        if domain not in _SUPPORTED_DOMAINS:
            continue
        attrs = dict(state.attributes)
        snapshots.append(DiscoveredEntitySnapshot(
            entity_id=eid,
            domain=domain,
            name=str(state.name or eid)[:120],
            state=state.state,
            unit=str(attrs.get(ATTR_UNIT_OF_MEASUREMENT) or ""),
            device_class=str(attrs.get(ATTR_DEVICE_CLASS) or "").lower(),
            state_class=str(attrs.get("state_class") or ""),
            supported_features=int(attrs.get("supported_features") or 0),
            attributes=attrs,
            is_virtual_or_unregistered=True,
            freshness_seconds=_freshness_s(state, now),
        ))

    # Detect presence of Home Assistant Energy Dashboard safely without private API coupling.
    energy_present = "energy" in getattr(hass, "data", {})
    return run_building_discovery(
        floors,
        rooms,
        ha_devices,
        snapshots,
        building_id=building_id,
        energy_config={"configured": True} if energy_present else None,
    )
