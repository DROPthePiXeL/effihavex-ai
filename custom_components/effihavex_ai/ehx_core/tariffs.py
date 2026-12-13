"""Local tariff vintages and exact settlement for explicitly configured rules."""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from enum import StrEnum
import re

from .contracts import required_text, validate_schema
from .engineering import Unit, finite_decimal
from .temporal import TimeInterval, as_utc

TARIFF_RULE_SCHEMA_VERSION = 1
TARIFF_DECIMAL_PRECISION = 50


def validate_currency_code(currency: object) -> None:
    if not isinstance(currency, str) or re.fullmatch(r"[A-Z]{3}", currency) is None:
        raise ValueError("currency must be a three-letter uppercase code")


class RoundingRule(StrEnum):
    HALF_UP = "half_up"
    HALF_EVEN = "half_even"


@dataclass(frozen=True, slots=True)
class PriceWindow:
    """Rates per kWh. A positive export rate is a credit to the customer."""

    interval: TimeInterval
    import_rate: Decimal
    export_rate: Decimal

    def __post_init__(self) -> None:
        for field_name in ("import_rate", "export_rate"):
            object.__setattr__(self, field_name, finite_decimal(getattr(self, field_name)))


@dataclass(frozen=True, slots=True)
class TariffSchedule:
    tariff_id: str
    revision: str
    published_at: datetime
    currency: str
    windows: tuple[PriceWindow, ...]
    source: str
    schema_version: int = TARIFF_RULE_SCHEMA_VERSION
    _starts: tuple[datetime, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        validate_schema(self.schema_version, TARIFF_RULE_SCHEMA_VERSION)
        for name in ("tariff_id", "revision", "source"):
            required_text(getattr(self, name), name)
        validate_currency_code(self.currency)
        object.__setattr__(self, "published_at", as_utc(self.published_at))
        windows = tuple(self.windows)
        if not windows:
            raise ValueError("a tariff schedule requires at least one price window")
        for first, second in zip(windows, windows[1:]):
            if first.interval.end > second.interval.start:
                raise ValueError("price windows must be ordered and cannot overlap")
        object.__setattr__(self, "windows", windows)
        object.__setattr__(self, "_starts", tuple(window.interval.start for window in windows))

    def rate_for(self, interval: TimeInterval, *, as_of: datetime) -> PriceWindow:
        if as_utc(as_of) < self.published_at:
            raise ValueError("tariff vintage was unavailable at the requested time")
        index = bisect_right(self._starts, interval.start) - 1
        if index < 0 or self.windows[index].interval.end < interval.end:
            raise ValueError("no single tariff window covers the entire interval")
        return self.windows[index]


@dataclass(frozen=True, slots=True)
class SettlementRule:
    rule_id: str
    revision: str
    effective: TimeInterval
    currency: str
    fixed_charge: Decimal = Decimal(0)
    demand_rate: Decimal = Decimal(0)
    rounding: RoundingRule = RoundingRule.HALF_UP
    minor_units: int = 2
    schema_version: int = TARIFF_RULE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version, TARIFF_RULE_SCHEMA_VERSION)
        required_text(self.rule_id, "settlement rule")
        required_text(self.revision, "rule revision")
        validate_currency_code(self.currency)
        if type(self.minor_units) is not int or not 0 <= self.minor_units <= 4:
            raise ValueError("currency precision must be between zero and four decimal places")
        object.__setattr__(self, "rounding", RoundingRule(self.rounding))
        for name in ("fixed_charge", "demand_rate"):
            value = finite_decimal(getattr(self, name))
            if value < 0:
                raise ValueError("fixed and demand charges must be non-negative")
            object.__setattr__(self, name, value)

    def round_amount(self, amount: Decimal) -> Decimal:
        mode = ROUND_HALF_UP if self.rounding is RoundingRule.HALF_UP else ROUND_HALF_EVEN
        return amount.quantize(Decimal(1).scaleb(-self.minor_units), rounding=mode)


@dataclass(frozen=True, slots=True)
class GridEnergy:
    """Measured or scheduled directional energy magnitudes in kWh."""

    interval: TimeInterval
    import_kwh: Decimal
    export_kwh: Decimal

    def __post_init__(self) -> None:
        for name in ("import_kwh", "export_kwh"):
            amount = finite_decimal(getattr(self, name))
            if amount < 0:
                raise ValueError(f"{name} must be a non-negative magnitude in {Unit.KWH}")
            object.__setattr__(self, name, amount)


@dataclass(frozen=True, slots=True)
class Settlement:
    currency: str
    tariff_revision: str
    rule_revision: str
    import_cost: Decimal
    export_credit: Decimal
    peak_kw: Decimal
    demand_cost: Decimal
    fixed_charge: Decimal
    unrounded_total: Decimal
    amount_due: Decimal


@dataclass(frozen=True, slots=True)
class CostProjection:
    """Linear energy coefficients and maximum import power demand term."""

    intervals: tuple[TimeInterval, ...]
    energy_coefficients: tuple[tuple[Decimal, Decimal], ...]
    demand_rate: Decimal
    fixed_charge: Decimal
    peak_floor_kw: Decimal = Decimal(0)

    def components(
        self, energy: tuple[GridEnergy, ...]
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        if tuple(record.interval for record in energy) != self.intervals:
            raise ValueError("energy intervals must match the priced billing intervals")
        with localcontext(prec=TARIFF_DECIMAL_PRECISION):
            import_cost = Decimal(0)
            export_credit = Decimal(0)
            peak_kw = self.peak_floor_kw
            for record, (import_rate, export_coefficient) in zip(energy, self.energy_coefficients, strict=True):
                import_cost += record.import_kwh * import_rate
                export_credit -= record.export_kwh * export_coefficient
                peak_kw = max(peak_kw, record.import_kwh / record.interval.duration_hours)
            return import_cost, export_credit, peak_kw, peak_kw * self.demand_rate

    def evaluate(self, energy: tuple[GridEnergy, ...]) -> Decimal:
        with localcontext(prec=TARIFF_DECIMAL_PRECISION):
            imports, export_credit, _, demand = self.components(energy)
            return imports - export_credit + demand + self.fixed_charge


def project_cost(
    tariff: TariffSchedule, rule: SettlementRule, billing: TimeInterval,
    intervals: tuple[TimeInterval, ...], *, as_of: datetime, peak_floor_kw: Decimal = Decimal(0),
) -> CostProjection:
    """Project the same tariff rules consumed by settlement into solver coefficients."""
    if tariff.currency != rule.currency:
        raise ValueError("tariff and settlement rule currencies differ")
    if not rule.effective.start <= billing.start < billing.end <= rule.effective.end:
        raise ValueError("settlement rule is not effective for the entire billing period")
    peak_floor_kw = finite_decimal(peak_floor_kw)
    if peak_floor_kw < 0:
        raise ValueError("the existing demand peak must be non-negative")
    cursor = billing.start
    coefficients = []
    for interval in intervals:
        if interval.start != cursor or interval.end > billing.end:
            raise ValueError("billing intervals must cover the period contiguously")
        rate = tariff.rate_for(interval, as_of=as_of)
        coefficients.append((rate.import_rate, rate.export_rate.copy_negate()))
        cursor = interval.end
    if cursor != billing.end:
        raise ValueError("billing intervals must cover the entire period")
    return CostProjection(
        tuple(intervals), tuple(coefficients), rule.demand_rate, rule.fixed_charge, peak_floor_kw,
    )


def settle(
    tariff: TariffSchedule, rule: SettlementRule, billing: TimeInterval,
    energy: tuple[GridEnergy, ...], *, as_of: datetime,
) -> Settlement:
    """Settle one fully metered period, rounding the final amount once."""
    projection = project_cost(tariff, rule, billing, tuple(row.interval for row in energy), as_of=as_of)
    with localcontext(prec=TARIFF_DECIMAL_PRECISION):
        imports, export_credit, peak_kw, demand = projection.components(energy)
        total = imports - export_credit + demand + rule.fixed_charge
        return Settlement(
            rule.currency, tariff.revision, rule.revision, imports, export_credit,
            peak_kw, demand, rule.fixed_charge, total, rule.round_amount(total),
        )
