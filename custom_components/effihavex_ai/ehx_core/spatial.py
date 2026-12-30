"""Versioned spatial digital-twin contract for future 2D/3D floor-plan visualization.

This module defines only the validated data schema and GLB/glTF asset security
policy. It does NOT include a 3D rendering engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from math import isfinite
import re

from .contracts import required_text

SPATIAL_SCHEMA_VERSION = 1
ALLOWED_MODEL_EXTENSIONS = frozenset({".glb", ".gltf"})
MAX_MODEL_ASSET_BYTES = 25 * 1024 * 1024  # 25 MiB cap for future local uploads
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _check_id(value: str, field: str) -> str:
    required_text(value, field)
    if not _SAFE_ID.fullmatch(value):
        raise ValueError(f"{field} must match [A-Za-z0-9._-]{{1,64}}")
    return value


@dataclass(frozen=True, slots=True)
class ModelAssetRef:
    """Validated reference to a local GLB/glTF model asset (no external URLs or traversal)."""

    relative_path: str
    sha256: str
    size_bytes: int
    allow_external_buffers: bool = False

    def __post_init__(self) -> None:
        if "://" in self.relative_path or "\\" in self.relative_path or self.relative_path.startswith("/"):
            raise ValueError("model asset path must be a local relative POSIX path")
        parsed = PurePosixPath(self.relative_path)
        if ".." in parsed.parts or parsed.suffix.lower() not in ALLOWED_MODEL_EXTENSIONS:
            raise ValueError("model asset must be a safe .glb or .gltf relative path")
        if not re.fullmatch(r"^[0-9a-f]{64}$", self.sha256):
            raise ValueError("model asset requires a lowercase SHA-256 digest")
        if type(self.size_bytes) is not int or not 1 <= self.size_bytes <= MAX_MODEL_ASSET_BYTES:
            raise ValueError("model asset size exceeds the 25 MiB limit")
        if self.allow_external_buffers:
            raise ValueError("external network buffers/textures in glTF assets are forbidden")


@dataclass(frozen=True, slots=True)
class SpatialObject:
    object_id: str
    label: str
    kind: str  # e.g., "inverter", "battery", "heat_pump", "sensor", "ev_charger"
    position: tuple[float, float, float]
    entity_ids: tuple[str, ...] = ()
    device_profile_id: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.object_id, "object_id")
        required_text(self.label, "label")
        _check_id(self.kind, "kind")
        if len(self.position) != 3 or not all(type(v) in (int, float) and isfinite(v) for v in self.position):
            raise ValueError("position must be 3 finite coordinates (x, y, z) in metres")


@dataclass(frozen=True, slots=True)
class SpatialRoom:
    room_id: str
    name: str
    thermal_zone_id: str | None = None
    area_m2: float | None = None
    objects: tuple[SpatialObject, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.room_id, "room_id")
        required_text(self.name, "name")
        if self.area_m2 is not None and (type(self.area_m2) not in (int, float) or not isfinite(self.area_m2) or self.area_m2 <= 0):
            raise ValueError("area_m2 must be finite and positive")


@dataclass(frozen=True, slots=True)
class SpatialFloor:
    floor_id: str
    label: str
    elevation_m: float
    rooms: tuple[SpatialRoom, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.floor_id, "floor_id")
        required_text(self.label, "label")
        if type(self.elevation_m) not in (int, float) or not isfinite(self.elevation_m):
            raise ValueError("elevation_m must be finite")


@dataclass(frozen=True, slots=True)
class SpatialScene:
    """Top-level building spatial schema (ready for future 2D/3D viewer plugins)."""

    building_id: str
    name: str
    floors: tuple[SpatialFloor, ...]
    model_asset: ModelAssetRef | None = None
    schema_version: int = SPATIAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SPATIAL_SCHEMA_VERSION:
            raise ValueError("unsupported spatial schema version")
        _check_id(self.building_id, "building_id")
        required_text(self.name, "name")
        if len({f.floor_id for f in self.floors}) != len(self.floors):
            raise ValueError("floor IDs must be unique")

    def mapped_entity_ids(self) -> frozenset[str]:
        return frozenset(
            eid
            for floor in self.floors
            for room in floor.rooms
            for obj in room.objects
            for eid in obj.entity_ids
        )
