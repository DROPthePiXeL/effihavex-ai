"""Engineering quantities and lossless signed-flow classification."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
import re

Number = Decimal | int | float | str
_DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def finite_decimal(value: Number) -> Decimal:
    """Convert decimal-compatible input without accepting flags or nonfinite values."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float, str)):
        raise ValueError("a finite numeric value is required")
    if isinstance(value, str) and _DECIMAL_TEXT.fullmatch(value.strip()) is None:
        raise ValueError("a finite numeric value is required")
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("a finite numeric value is required") from error
    if not result.is_finite():
        raise ValueError("a finite numeric value is required")
    return result


class Dimension(StrEnum):
    POWER = "power"
    ENERGY = "energy"
    TEMPERATURE = "temperature"
    CURRENT = "current"
    VOLTAGE = "voltage"
    PERCENTAGE = "percentage"
    VOLUME = "volume"
    FLOW_RATE = "flow_rate"
    CONCENTRATION = "concentration"
    ILLUMINANCE = "illuminance"
    HUMIDITY = "humidity"


class Unit(StrEnum):
    W = "W"
    KW = "kW"
    MW = "MW"
    WH = "Wh"
    KWH = "kWh"
    MWH = "MWh"
    CELSIUS = "°C"
    FAHRENHEIT = "°F"
    KELVIN = "K"
    AMPERE = "A"
    VOLT = "V"
    PERCENT = "%"
    M3 = "m³"
    LITER = "L"
    L_PER_MIN = "L/min"
    M3_PER_HOUR = "m³/h"
    PPM = "ppm"
    UG_M3 = "µg/m³"
    LUX = "lx"
    RELATIVE_HUMIDITY = "%RH"

    @property
    def dimension(self) -> Dimension:
        return _UNIT_SCALES[self][0]


_UNIT_SCALES = {
    Unit.W: (Dimension.POWER, Decimal("0.001")),
    Unit.KW: (Dimension.POWER, Decimal(1)),
    Unit.MW: (Dimension.POWER, Decimal(1000)),
    Unit.WH: (Dimension.ENERGY, Decimal("0.001")),
    Unit.KWH: (Dimension.ENERGY, Decimal(1)),
    Unit.MWH: (Dimension.ENERGY, Decimal(1000)),
    Unit.CELSIUS: (Dimension.TEMPERATURE, Decimal(1)),
    Unit.FAHRENHEIT: (Dimension.TEMPERATURE, Decimal(1)),
    Unit.KELVIN: (Dimension.TEMPERATURE, Decimal(1)),
    Unit.AMPERE: (Dimension.CURRENT, Decimal(1)),
    Unit.VOLT: (Dimension.VOLTAGE, Decimal(1)),
    Unit.PERCENT: (Dimension.PERCENTAGE, Decimal(1)),
    Unit.M3: (Dimension.VOLUME, Decimal(1)),
    Unit.LITER: (Dimension.VOLUME, Decimal("0.001")),
    Unit.L_PER_MIN: (Dimension.FLOW_RATE, Decimal("0.06")),
    Unit.M3_PER_HOUR: (Dimension.FLOW_RATE, Decimal(1)),
    Unit.PPM: (Dimension.CONCENTRATION, Decimal(1)),
    Unit.UG_M3: (Dimension.CONCENTRATION, Decimal(1)),
    Unit.LUX: (Dimension.ILLUMINANCE, Decimal(1)),
    Unit.RELATIVE_HUMIDITY: (Dimension.HUMIDITY, Decimal(1)),
}
_CANONICAL = {
    Dimension.POWER: Unit.KW,
    Dimension.ENERGY: Unit.KWH,
    Dimension.TEMPERATURE: Unit.CELSIUS,
    Dimension.CURRENT: Unit.AMPERE,
    Dimension.VOLTAGE: Unit.VOLT,
    Dimension.PERCENTAGE: Unit.PERCENT,
    Dimension.VOLUME: Unit.M3,
    Dimension.FLOW_RATE: Unit.M3_PER_HOUR,
    Dimension.CONCENTRATION: Unit.PPM,
    Dimension.ILLUMINANCE: Unit.LUX,
    Dimension.HUMIDITY: Unit.RELATIVE_HUMIDITY,
}


@dataclass(frozen=True, slots=True, init=False)
class Quantity:
    value: Decimal
    unit: Unit

    def __init__(self, value: Number, unit: Unit) -> None:
        object.__setattr__(self, "value", finite_decimal(value))
        object.__setattr__(self, "unit", Unit(unit))

    def to(self, target: Unit) -> Quantity:
        target = Unit(target)
        if self.unit is target:
            return self
        dimension, source_scale = _UNIT_SCALES[self.unit]
        target_dimension, target_scale = _UNIT_SCALES[target]
        if dimension is not target_dimension:
            raise ValueError(f"cannot convert {self.unit} to {target}")
        if dimension is Dimension.TEMPERATURE:
            celsius = self.value
            if self.unit is Unit.FAHRENHEIT:
                celsius = (self.value - 32) * 5 / 9
            elif self.unit is Unit.KELVIN:
                celsius = self.value - Decimal("273.15")
            if target is Unit.FAHRENHEIT:
                return Quantity(celsius * 9 / 5 + 32, target)
            if target is Unit.KELVIN:
                return Quantity(celsius + Decimal("273.15"), target)
            return Quantity(celsius, target)
        return Quantity(self.value * source_scale / target_scale, target)

    def canonical(self) -> Quantity:
        return self.to(_CANONICAL[self.unit.dimension])


class Polarity(StrEnum):
    """How a source defines its positive direction across a chosen boundary."""

    POSITIVE_INBOUND = "positive_inbound"
    POSITIVE_OUTBOUND = "positive_outbound"


@dataclass(frozen=True, slots=True)
class DirectedMagnitudes:
    inbound: Quantity
    outbound: Quantity


def split_signed_flow(quantity: Quantity, polarity: Polarity) -> DirectedMagnitudes:
    """Project a signed reading onto non-negative canonical flow magnitudes."""
    quantity = quantity.canonical()
    if quantity.unit.dimension not in (Dimension.POWER, Dimension.ENERGY):
        raise ValueError("a flow must represent power or energy")
    value = quantity.value
    if Polarity(polarity) is Polarity.POSITIVE_OUTBOUND:
        value = -value
    return DirectedMagnitudes(
        inbound=Quantity(max(Decimal(0), value), quantity.unit),
        outbound=Quantity(max(Decimal(0), -value), quantity.unit),
    )
