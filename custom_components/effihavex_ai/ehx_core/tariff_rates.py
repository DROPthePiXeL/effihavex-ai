"""Bounded energy price inputs and Decimal directional value estimates."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, localcontext
from enum import StrEnum
import re
from typing import Self

from .engineering import Number, Quantity, Unit, finite_decimal
from .tariffs import TARIFF_DECIMAL_PRECISION, validate_currency_code


_ENTITY_ID = re.compile(r"(?:sensor|number|input_number)\.[a-z0-9_]{1,200}")
_PRICE_UNIT = re.compile(r"([A-Za-z]{3}|[zZ][łŁ])\s*/\s*(kWh|MWh)")
_MAX_ABS_RATE = Decimal(1_000_000)
_MIN_ABS_RATE = Decimal("1e-18")
_MAX_INPUT_DIGITS = TARIFF_DECIMAL_PRECISION
_MAX_INPUT_LENGTH = 80


class InvalidPriceUnit(ValueError):
    """An entity does not expose a recognized per-energy price unit."""


class PriceCurrencyMismatch(ValueError):
    """An entity uses a different currency from its tariff profile."""


def normalize_currency_code(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value):
        raise ValueError("currency must be a three-letter code")
    currency = value.upper()
    validate_currency_code(currency)
    return currency


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if value.is_zero():
        return "0"
    with localcontext(prec=max(TARIFF_DECIMAL_PRECISION, len(value.as_tuple().digits))):
        normalized = value.normalize()
    if normalized.adjusted() < -18:
        return str(normalized)
    return format(normalized, "f")


def _rate(value: Number, factor: Decimal = Decimal(1)) -> Decimal:
    """Validate a finite price per kWh, optionally converting its energy denominator."""
    if isinstance(value, str) and len(value) > _MAX_INPUT_LENGTH:
        raise ValueError("price exceeds the supported number length")
    rate = finite_decimal(value)
    if rate.is_zero():
        return Decimal(0)
    if len(rate.as_tuple().digits) > _MAX_INPUT_DIGITS or not -18 <= rate.adjusted() <= 9:
        raise ValueError("price is outside the supported numeric range")
    with localcontext(prec=_MAX_INPUT_DIGITS):
        normalized = rate * factor
    if not _MIN_ABS_RATE <= normalized.copy_abs() <= _MAX_ABS_RATE:
        raise ValueError("price is outside the supported range per kWh")
    return normalized


@dataclass(frozen=True, slots=True)
class PriceUnit:
    currency: str
    factor_to_kwh: Decimal


def parse_price_unit(unit: object) -> PriceUnit:
    """Parse an explicit currency and energy denominator without applying exchange rates."""
    if not isinstance(unit, str) or len(unit) > 24 or (match := _PRICE_UNIT.fullmatch(unit.strip())) is None:
        raise InvalidPriceUnit("price unit must declare currency per kWh or MWh")
    currency, energy_unit = match.groups()
    currency = "PLN" if currency.casefold() == "zł" else normalize_currency_code(currency)
    factor = Decimal(1) / Quantity(1, Unit(energy_unit)).to(Unit.KWH).value
    return PriceUnit(currency, factor)


def normalize_entity_price(value: Number, unit: object, currency: str) -> Decimal:
    """Return a current entity price in the profile currency per kWh."""
    parsed = parse_price_unit(unit)
    if parsed.currency != normalize_currency_code(currency):
        raise PriceCurrencyMismatch("entity price currency differs from the profile currency")
    return _rate(value, parsed.factor_to_kwh)


class PriceSourceMode(StrEnum):
    UNCONFIGURED = "unconfigured"
    MANUAL = "manual"
    ENTITY = "entity"


@dataclass(frozen=True, slots=True)
class PriceSource:
    """One directional price whose source is explicitly selected."""

    mode: PriceSourceMode = PriceSourceMode.UNCONFIGURED
    value: Decimal | None = None
    entity_id: str | None = None

    def __post_init__(self) -> None:
        mode = PriceSourceMode(self.mode)
        object.__setattr__(self, "mode", mode)
        if mode is PriceSourceMode.MANUAL:
            if self.value is None or self.entity_id is not None:
                raise ValueError("a manual price requires only a value per kWh")
            object.__setattr__(self, "value", _rate(self.value))
        elif mode is PriceSourceMode.ENTITY:
            if (self.value is not None or not isinstance(self.entity_id, str)
                    or _ENTITY_ID.fullmatch(self.entity_id) is None):
                raise ValueError("an entity price requires only a valid numeric entity ID")
        elif self.value is not None or self.entity_id is not None:
            raise ValueError("an unconfigured price has no value or entity")

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if not isinstance(data, Mapping) or data.keys() - {"mode", "value", "entity_id"}:
            raise ValueError("invalid price source fields")
        return cls(**data)

    def as_dict(self) -> dict[str, str | None]:
        return {"mode": self.mode.value, "value": _decimal_text(self.value), "entity_id": self.entity_id}


@dataclass(frozen=True, slots=True)
class IndicativeEnergyValue:
    import_cost: Decimal | None
    export_value: Decimal | None
    net_cost: Decimal | None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "import_cost": _decimal_text(self.import_cost),
            "export_value": _decimal_text(self.export_value),
            "net_cost": _decimal_text(self.net_cost),
        }


def _energy_component(energy_kwh: Number | None, rate_per_kwh: Number | None) -> Decimal | None:
    if energy_kwh is None:
        return None
    amount = finite_decimal(energy_kwh)
    if not 0 <= amount <= Decimal(1_000_000_000):
        raise ValueError("directional energy is outside the supported nonnegative range")
    return amount * _rate(rate_per_kwh) if rate_per_kwh is not None else None


def indicative_energy_value(
    *, import_kwh: Number | None, export_kwh: Number | None,
    import_rate: Number | None, export_rate: Number | None,
) -> IndicativeEnergyValue:
    """Value directed energy at available rates with the settlement sign convention."""
    with localcontext(prec=TARIFF_DECIMAL_PRECISION):
        import_cost = _energy_component(import_kwh, import_rate)
        export_value = _energy_component(export_kwh, export_rate)
        net = import_cost - export_value if import_cost is not None and export_value is not None else None
    return IndicativeEnergyValue(import_cost, export_value, net)
