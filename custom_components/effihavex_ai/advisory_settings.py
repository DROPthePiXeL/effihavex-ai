"""Configuration for recommendations based on live Home Assistant sensors."""

from dataclasses import asdict, dataclass, fields
from hashlib import sha256
import json
from math import isfinite
import re
from typing import ClassVar, Self


_SENSOR_ID = re.compile(r"sensor\.[a-z0-9_]{1,200}")
_STRATEGIES = ("flexible_load", "battery")
_GRID_SOURCE_TYPES = ("signed", "split")
_SENSORS = {
    "grid_entity_id": "power", "grid_import_entity_id": "power", "grid_export_entity_id": "power",
    "battery_power_entity_id": "power", "battery_soc_entity_id": "percent",
}
_LIMITS = {
    "flexible_load_kw": (0, 10_000, "kW"),
    "margin_kw": (0, 10_000, "kW"),
    "max_age_seconds": (5, 600, "s"),
    "battery_capacity_kwh": (0, 100_000, "kWh"),
    "min_soc": (0, 100, "%"),
    "max_soc": (0, 100, "%"),
    "max_charge_kw": (0, 10_000, "kW"),
    "max_discharge_kw": (0, 10_000, "kW"),
    "charge_efficiency": (0, 1, None),
    "discharge_efficiency": (0, 1, None),
}
_BATTERY_ONLY = {
    "battery_power_entity_id", "battery_positive_discharge", "battery_soc_entity_id",
    "battery_capacity_kwh", "min_soc", "max_soc", "max_charge_kw", "max_discharge_kw",
    "charge_efficiency", "discharge_efficiency",
}
_CHOICES = {"strategy": _STRATEGIES, "grid_source_type": _GRID_SOURCE_TYPES}
_GRID_DEPENDENCIES = {
    "grid_entity_id": "signed", "grid_positive_import": "signed",
    "grid_import_entity_id": "split", "grid_export_entity_id": "split",
}


@dataclass(frozen=True, slots=True)
class AdvisorySettings:
    schema_version: ClassVar[int] = 2
    enabled: bool = False
    strategy: str = "flexible_load"
    grid_entity_id: str = ""
    grid_positive_import: bool = True
    flexible_load_kw: float = 1.0
    margin_kw: float = 0.2
    max_age_seconds: int = 90
    battery_power_entity_id: str = ""
    battery_positive_discharge: bool = True
    battery_soc_entity_id: str = ""
    battery_capacity_kwh: float = 0.0
    min_soc: float = 20.0
    max_soc: float = 90.0
    max_charge_kw: float = 0.0
    max_discharge_kw: float = 0.0
    charge_efficiency: float = 0.9
    discharge_efficiency: float = 0.9
    grid_source_type: str = "signed"
    grid_import_entity_id: str = ""
    grid_export_entity_id: str = ""

    def __post_init__(self) -> None:
        for field in ("enabled", "grid_positive_import", "battery_positive_discharge"):
            if type(getattr(self, field)) is not bool:
                raise ValueError(f"{field} must be a boolean")
        for field in _SENSORS:
            value = getattr(self, field)
            if not isinstance(value, str) or (value and not _SENSOR_ID.fullmatch(value)):
                raise ValueError(f"{field} must identify a sensor")
        if self.strategy not in _STRATEGIES:
            raise ValueError("unknown advisory strategy")
        if self.grid_source_type not in _GRID_SOURCE_TYPES:
            raise ValueError("unknown grid sensor configuration")
        if type(self.max_age_seconds) is not int:
            raise ValueError("maximum reading age must be 5–600 seconds")
        for field, (minimum, maximum, _) in _LIMITS.items():
            value = getattr(self, field)
            if type(value) not in (int, float) or not minimum <= value <= maximum or not isfinite(value):
                raise ValueError(f"{field} is outside its supported range")
            if field != "max_age_seconds":
                object.__setattr__(self, field, float(value))
        if self.min_soc >= self.max_soc:
            raise ValueError("minimum battery SOC must be below maximum SOC")
        if not 0 < self.charge_efficiency <= 1:
            raise ValueError("charge efficiency must be greater than zero and at most one")
        if not 0 < self.discharge_efficiency <= 1:
            raise ValueError("discharge efficiency must be greater than zero and at most one")

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if type(data) is not dict or set(data) - {field.name for field in fields(cls)} - {"schema_version"}:
            raise ValueError("unknown advisory configuration fields")
        settings = dict(data)
        version = settings.pop("schema_version", cls.schema_version)
        if type(version) is not int or version not in (1, cls.schema_version):
            raise ValueError("unsupported advisory settings version")
        if version == 1 and {"grid_source_type", "grid_import_entity_id", "grid_export_entity_id"} & settings.keys():
            raise ValueError("configuration version 1 only supports a signed grid sensor")
        return cls(**settings)

    @classmethod
    def schema(cls) -> dict[str, dict]:
        """Describe editable fields using the same bounds enforced on apply."""
        types = {bool: "boolean", int: "integer", float: "number", str: "string"}
        result = {}
        for definition in fields(cls):
            key = definition.name
            minimum, maximum, unit = _LIMITS.get(key, (None, None, None))
            strategy = "battery" if key in _BATTERY_ONLY else "flexible_load" if key == "flexible_load_kw" else None
            dependencies = {"strategy": strategy} if strategy else {}
            if grid_type := _GRID_DEPENDENCIES.get(key):
                dependencies["grid_source_type"] = grid_type
            result[key] = {
                "id": key, "type": types[definition.type], "default": definition.default,
                "label_key": key, "description_key": f"{key}_description",
                "minimum": minimum, "maximum": maximum, "unit": unit,
                "choices": list(_CHOICES[key]) if key in _CHOICES else None,
                "sensor_dimension": _SENSORS.get(key), "scope": "advisory",
                "visibility": "admin", "restart_required": False,
                "safety_impact": "recommendations_only", "source": "administrator",
                "dependencies": dependencies,
                "schema_version": cls.schema_version,
            }
        return result

    @property
    def revision(self) -> str:
        body = asdict(self)
        body["schema_version"] = self.schema_version
        return sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def validate_enabled(self) -> None:
        self.configured_sources()
        if self.strategy == "flexible_load" and not self.flexible_load_kw:
            raise ValueError("enter the positive expected power draw of the flexible load")
        if self.strategy == "battery":
            if not self.battery_capacity_kwh or not (self.max_charge_kw or self.max_discharge_kw):
                raise ValueError("enter the battery capacity and at least one positive power limit")

    def configured_sources(self, *, require_complete: bool = True) -> dict[str, str]:
        """Return distinct assignments for the active roles, even in a disabled draft."""
        if self.grid_source_type == "split":
            sources = {"grid_import": self.grid_import_entity_id, "grid_export": self.grid_export_entity_id}
        else:
            sources = {"grid_power": self.grid_entity_id}
        if self.strategy == "battery":
            sources.update(battery_power=self.battery_power_entity_id, soc=self.battery_soc_entity_id)
        if require_complete and not all(sources.values()):
            raise ValueError("select every power and state of charge sensor required by this strategy")
        sources = {role: source for role, source in sources.items() if source}
        if len(set(sources.values())) != len(sources):
            raise ValueError("select a distinct sensor for each measurement")
        return sources
