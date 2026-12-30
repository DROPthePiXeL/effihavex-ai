"""Shared domain metadata and operating modes."""

from enum import StrEnum

SCHEMA_VERSION = 1


class OperatingMode(StrEnum):
    DISABLED = "disabled"
    MONITOR = "monitor"
    SIMULATION = "simulation"
    SHADOW = "shadow"
    ADVISORY = "advisory"
    ASSISTED_CONTROL = "assisted_control"
    AUTONOMOUS_CONTROL = "autonomous_control"


def required_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


def validate_schema(version: int, expected: int = SCHEMA_VERSION) -> None:
    if type(version) is not int or version != expected:
        raise ValueError(f"unsupported schema version: {version!r}")
