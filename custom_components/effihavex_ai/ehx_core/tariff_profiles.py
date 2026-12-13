"""Editable energy tariff profiles with base prices and optional calendar rules."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
import re
from typing import Self

from .contracts import validate_schema
from .tariff_calendar import TariffCalendar
from .tariff_rates import (
    IndicativeEnergyValue, InvalidPriceUnit, PriceCurrencyMismatch, PriceSource, PriceSourceMode, PriceUnit,
    indicative_energy_value, normalize_currency_code, normalize_entity_price, parse_price_unit,
)
from .temporal import as_utc

__all__ = [
    "DEFAULT_PRICE_MAX_AGE_SECONDS", "MAX_PRICE_MAX_AGE_SECONDS", "MAX_TARIFF_PROFILES",
    "MIN_PRICE_MAX_AGE_SECONDS", "TARIFF_PROFILE_SCHEMA_VERSION", "IndicativeEnergyValue",
    "InvalidPriceUnit", "PriceCurrencyMismatch", "PriceSource", "PriceSourceMode", "PriceUnit",
    "ResolvedTariffPrices", "TariffCatalog", "TariffProfile", "indicative_energy_value", "normalize_entity_price",
    "parse_price_unit",
]

TARIFF_PROFILE_SCHEMA_VERSION = 1
MAX_TARIFF_PROFILES = 8
DEFAULT_PRICE_MAX_AGE_SECONDS = 3600
MIN_PRICE_MAX_AGE_SECONDS = 5
MAX_PRICE_MAX_AGE_SECONDS = 86400

_PROFILE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


@dataclass(frozen=True, slots=True)
class ResolvedTariffPrices:
    """Selected price sources and the next configured calendar boundary, if any."""

    import_price: PriceSource
    export_price: PriceSource
    rule_id: str | None = None
    rule_name: str | None = None
    next_boundary: datetime | None = None


@dataclass(frozen=True, slots=True)
class TariffProfile:
    """Editable import and export price sources in a single currency."""

    id: str
    name: str
    currency: str
    import_price: PriceSource = PriceSource()
    export_price: PriceSource = PriceSource()
    max_age_seconds: int = DEFAULT_PRICE_MAX_AGE_SECONDS
    calendar: TariffCalendar | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or _PROFILE_ID.fullmatch(self.id) is None:
            raise ValueError("invalid tariff profile ID")
        if not isinstance(self.name, str) or len(self.name) > 64 or not self.name.isprintable():
            raise ValueError("a tariff profile name must contain 1 to 64 printable characters")
        name = self.name.strip()
        if not name:
            raise ValueError("a tariff profile name is required")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "currency", normalize_currency_code(self.currency))
        if not isinstance(self.import_price, PriceSource) or not isinstance(self.export_price, PriceSource):
            raise ValueError("import and export prices require price sources")
        if type(self.max_age_seconds) is not int or not (
            MIN_PRICE_MAX_AGE_SECONDS <= self.max_age_seconds <= MAX_PRICE_MAX_AGE_SECONDS
        ):
            raise ValueError("maximum price age must be 5 to 86400 seconds")
        if self.calendar is not None and not isinstance(self.calendar, TariffCalendar):
            raise ValueError("invalid tariff profile calendar")

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if not isinstance(data, Mapping) or data.keys() - {
            "id", "name", "currency", "import_price", "export_price", "max_age_seconds", "calendar",
        } or not {"id", "name", "currency"} <= data.keys():
            raise ValueError("invalid tariff profile fields")
        calendar = data.get("calendar")
        return cls(
            id=data["id"],
            name=data["name"],
            currency=data["currency"],
            import_price=PriceSource.from_dict(data.get("import_price", {})),
            export_price=PriceSource.from_dict(data.get("export_price", {})),
            max_age_seconds=data.get("max_age_seconds", DEFAULT_PRICE_MAX_AGE_SECONDS),
            calendar=TariffCalendar.from_dict(calendar) if calendar is not None else None,
        )

    def as_dict(self) -> dict[str, object]:
        profile = {
            "id": self.id,
            "name": self.name,
            "currency": self.currency,
            "import_price": self.import_price.as_dict(),
            "export_price": self.export_price.as_dict(),
            "max_age_seconds": self.max_age_seconds,
        }
        if self.calendar is not None:
            profile["calendar"] = self.calendar.as_dict()
        return profile

    def resolve_prices(self, at: datetime) -> ResolvedTariffPrices:
        """Resolve base and rule sources without reading any external price state."""
        now = as_utc(at)
        if self.calendar is None:
            return ResolvedTariffPrices(self.import_price, self.export_price)
        selection = self.calendar.resolve(now)
        rule = selection.rule
        if rule is None:
            return ResolvedTariffPrices(self.import_price, self.export_price, next_boundary=selection.next_boundary)
        return ResolvedTariffPrices(
            rule.import_price if rule.import_price is not None else self.import_price,
            rule.export_price if rule.export_price is not None else self.export_price,
            rule.id, rule.name, selection.next_boundary,
        )


@dataclass(frozen=True, slots=True)
class TariffCatalog:
    """Bounded set of saved profiles and its selected active profile."""

    profiles: tuple[TariffProfile, ...] = ()
    active_profile_id: str | None = None
    schema_version: int = TARIFF_PROFILE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version, TARIFF_PROFILE_SCHEMA_VERSION)
        if not isinstance(self.profiles, (list, tuple)) or len(self.profiles) > MAX_TARIFF_PROFILES:
            raise ValueError("up to eight tariff profiles can be saved")
        profiles = tuple(self.profiles)
        if any(not isinstance(profile, TariffProfile) for profile in profiles):
            raise ValueError("invalid tariff profile")
        ids = {profile.id for profile in profiles}
        names = {profile.name.casefold() for profile in profiles}
        if len(ids) != len(profiles) or len(names) != len(profiles):
            raise ValueError("tariff profile IDs and names must be distinct")
        if self.active_profile_id is not None and (
            not isinstance(self.active_profile_id, str) or self.active_profile_id not in ids
        ):
            raise ValueError("the active tariff profile must exist in the catalog")
        object.__setattr__(self, "profiles", profiles)

    @property
    def active_profile(self) -> TariffProfile | None:
        return next((profile for profile in self.profiles if profile.id == self.active_profile_id), None)

    @property
    def revision(self) -> str:
        payload = json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return sha256(payload.encode()).hexdigest()

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if not isinstance(data, Mapping) or data.keys() - {"schema_version", "active_profile_id", "profiles"}:
            raise ValueError("invalid tariff catalog fields")
        schema_version = data.get("schema_version", TARIFF_PROFILE_SCHEMA_VERSION)
        validate_schema(schema_version, TARIFF_PROFILE_SCHEMA_VERSION)
        entries = data.get("profiles", [])
        if not isinstance(entries, list) or len(entries) > MAX_TARIFF_PROFILES:
            raise ValueError("up to eight tariff profiles can be saved")
        return cls(
            profiles=tuple(TariffProfile.from_dict(entry) for entry in entries),
            active_profile_id=data.get("active_profile_id"),
            schema_version=schema_version,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "active_profile_id": self.active_profile_id,
            "profiles": [profile.as_dict() for profile in self.profiles],
        }
