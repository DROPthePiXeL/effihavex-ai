"""Local, read-only advisory decisions from fresh, coherent electrical measurements."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from math import isfinite

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .engineering import DirectedMagnitudes, Number, Polarity, finite_decimal, split_signed_flow
from .measurements import Measurement
from .readiness import (
    DEFAULT_MAX_INPUT_SKEW, GridPower, SignalRole, SplitGridPower,
    assess_advisory_readiness, assess_split_grid_power,
)
from .temporal import TimeInterval, as_utc

DEFAULT_MAX_AGE = timedelta(seconds=30)
DEFAULT_BATTERY_HORIZON = timedelta(minutes=5)
DEFAULT_GUARD_MARGIN_KW = Decimal("0.2")
DEFAULT_DIRECTION_DEADBAND_KW = Decimal("0.05")
DEFAULT_REVERSAL_HYSTERESIS_KW = Decimal("0.05")
_POWER_TOLERANCE_KW = Decimal("0.001")
_READING_FIELDS = (
    "grid_import_kw", "grid_export_kw", "guard_margin_kw", "required_kw", "battery_power_kw", "soc_percent",
)


class AdvisoryStatus(StrEnum):
    PROPOSED = "proposed"
    STANDBY = "standby"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"


class AdvisoryAction(StrEnum):
    ENABLE_FLEXIBLE_LOAD = "enable_flexible_load"
    CHARGE_BATTERY = "charge_battery"
    DISCHARGE_BATTERY = "discharge_battery"
    STOP_BATTERY = "stop_battery"


class AdvisoryReason(StrEnum):
    POLICY_DISABLED = "policy_disabled"
    MISSING_MEASUREMENT = "missing_measurement"
    INVALID_MEASUREMENT = "invalid_measurement"
    STALE_MEASUREMENT = "stale_measurement"
    FUTURE_MEASUREMENT = "future_measurement"
    CONFIGURATION_REVISION_MISMATCH = "configuration_revision_mismatch"
    INCOHERENT_MEASUREMENTS = "incoherent_measurements"
    INSUFFICIENT_EXPORT = "insufficient_export"
    EXPORT_SURPLUS = "export_surplus"
    IMPORT_DEFICIT = "import_deficit"
    WITHIN_GUARD_MARGIN = "within_guard_margin"
    SOC_OUTSIDE_BOUNDS = "soc_outside_bounds"
    SOC_LIMIT_REACHED = "soc_limit_reached"
    BATTERY_POWER_LIMIT = "battery_power_limit"
    BATTERY_AT_TARGET = "battery_at_target"
    BATTERY_DIRECTION_CHANGE = "battery_direction_change"


@dataclass(frozen=True, slots=True)
class AdvisoryDecision:
    """Immutable proposal or abstention, scoped to one configuration revision.

    A battery proposal's positive power is its absolute AC target magnitude.
    A flexible load proposal's positive power is its configured additional draw.
    """

    status: AdvisoryStatus
    reason: AdvisoryReason
    evaluated_at: datetime
    configuration_revision: str
    action: AdvisoryAction | None = None
    proposed_kw: Decimal | None = None
    valid_until: datetime | None = None
    signal: SignalRole | None = None
    grid_import_kw: Decimal | None = None
    grid_export_kw: Decimal | None = None
    guard_margin_kw: Decimal | None = None
    required_kw: Decimal | None = None
    battery_power_kw: Decimal | None = None
    soc_percent: Decimal | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.configuration_revision, "configuration_revision")
        if self.signal is not None:
            object.__setattr__(self, "signal", SignalRole(self.signal))
        status = AdvisoryStatus(self.status)
        evaluated_at = as_utc(self.evaluated_at)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "reason", AdvisoryReason(self.reason))
        object.__setattr__(self, "evaluated_at", evaluated_at)
        for field in _READING_FIELDS:
            if (value := getattr(self, field)) is not None:
                object.__setattr__(self, field, finite_decimal(value))
        if status is AdvisoryStatus.PROPOSED:
            if self.action is None or self.proposed_kw is None or self.valid_until is None:
                raise ValueError("a proposal requires an action, power target and expiry")
            action = AdvisoryAction(self.action)
            target, valid_until = finite_decimal(self.proposed_kw), as_utc(self.valid_until)
            zero_allowed = action is AdvisoryAction.STOP_BATTERY
            if (target < 0 or (target == 0 and not zero_allowed) or (target > 0 and zero_allowed)
                    or valid_until <= evaluated_at):
                raise ValueError("a proposal requires valid power and future expiry")
            object.__setattr__(self, "action", action)
            object.__setattr__(self, "proposed_kw", target)
            object.__setattr__(self, "valid_until", valid_until)
        elif any(value is not None for value in (self.action, self.proposed_kw, self.valid_until)):
            raise ValueError("only a proposal carries action, target and expiry")

    def as_dict(self) -> dict[str, object]:
        """Serialize stable codes and decimal strings for a local consumer."""
        result = asdict(self)
        for field, value in result.items():
            if isinstance(value, Decimal):
                result[field] = str(value)
            elif isinstance(value, datetime):
                result[field] = value.isoformat()
            elif isinstance(value, StrEnum):
                result[field] = value.value
        return result


def _initial_decision(now: datetime, revision: str, enabled: bool, max_age: timedelta) -> AdvisoryDecision:
    if type(enabled) is not bool or max_age <= timedelta():
        raise ValueError("advisory requires Boolean enablement and positive freshness")
    return AdvisoryDecision(AdvisoryStatus.DISABLED, AdvisoryReason.POLICY_DISABLED, now, revision)


def _unavailable(
    decision: AdvisoryDecision, reason: AdvisoryReason, signal: SignalRole | None = None,
) -> AdvisoryDecision:
    return replace(decision, status=AdvisoryStatus.UNAVAILABLE, reason=reason, signal=signal)


def _guard_margin(value: Number) -> Decimal:
    margin = finite_decimal(value)
    if margin < 0 or not isfinite(margin):
        raise ValueError("guard margin must be finite and non-negative")
    return margin


def _grid_flow(
    grid: GridPower, polarity: Polarity, *, configuration_revision: str, now: datetime,
    max_age: timedelta, max_input_skew: timedelta,
) -> tuple[DirectedMagnitudes, datetime]:
    if isinstance(grid, SplitGridPower):
        composed = assess_split_grid_power(
            grid, configuration_revision=configuration_revision, now=now,
            max_age=max_age, max_input_skew=max_input_skew,
        )
        assert composed.net is not None and composed.observed_at is not None
        return split_signed_flow(composed.net, Polarity.POSITIVE_INBOUND), composed.observed_at
    assert grid is not None and grid.quantity is not None and grid.observed_at is not None
    return split_signed_flow(grid.quantity, polarity), grid.observed_at


def evaluate_flexible_load(
    grid_power: GridPower, *, flexible_load_kw: Number, configuration_revision: str,
    now: datetime, max_age: timedelta = DEFAULT_MAX_AGE,
    max_input_skew: timedelta = DEFAULT_MAX_INPUT_SKEW,
    grid_polarity: Polarity = Polarity.POSITIVE_INBOUND,
    guard_margin_kw: Number = DEFAULT_GUARD_MARGIN_KW, enabled: bool = True,
) -> AdvisoryDecision:
    """Propose headroom for one rated load from currently measured grid export."""
    decision = _initial_decision(now, configuration_revision, enabled, max_age)
    if not enabled:
        return decision
    rating = finite_decimal(flexible_load_kw)
    if rating <= 0 or not isfinite(rating):
        raise ValueError("flexible load rating must be finite and positive")
    guard = _guard_margin(guard_margin_kw)
    required = rating + guard
    decision = replace(decision, required_kw=required, guard_margin_kw=guard)
    readiness = assess_advisory_readiness(
        grid_power, strategy="flexible_load", configuration_revision=configuration_revision,
        now=now, max_age=max_age, max_input_skew=max_input_skew,
    )
    if readiness.issues:
        issue = readiness.issues[0]
        return _unavailable(decision, AdvisoryReason(issue.code), issue.signal)
    flow, observed_at = _grid_flow(
        grid_power, grid_polarity, configuration_revision=configuration_revision, now=now,
        max_age=max_age, max_input_skew=max_input_skew,
    )
    decision = replace(decision, grid_export_kw=flow.outbound.value, grid_import_kw=flow.inbound.value)
    if flow.outbound.value < required:
        return replace(decision, status=AdvisoryStatus.STANDBY, reason=AdvisoryReason.INSUFFICIENT_EXPORT)
    return replace(decision, status=AdvisoryStatus.PROPOSED, reason=AdvisoryReason.EXPORT_SURPLUS,
                   action=AdvisoryAction.ENABLE_FLEXIBLE_LOAD, proposed_kw=rating,
                   valid_until=observed_at + max_age)


def evaluate_battery(
    grid_power: GridPower, battery_power: Measurement | None, soc: Measurement | None, *,
    capacity_kwh: Number, minimum_soc_percent: Number, maximum_soc_percent: Number,
    maximum_charge_kw: Number, maximum_discharge_kw: Number, discharge_efficiency: Number,
    configuration_revision: str, now: datetime, max_age: timedelta = DEFAULT_MAX_AGE,
    max_input_skew: timedelta = DEFAULT_MAX_INPUT_SKEW, grid_polarity: Polarity = Polarity.POSITIVE_INBOUND,
    battery_polarity: Polarity = Polarity.POSITIVE_OUTBOUND,
    guard_margin_kw: Number = DEFAULT_GUARD_MARGIN_KW, horizon: timedelta = DEFAULT_BATTERY_HORIZON,
    charge_efficiency: Number = 1,
    direction_deadband_kw: Number = DEFAULT_DIRECTION_DEADBAND_KW,
    reversal_hysteresis_kw: Number = DEFAULT_REVERSAL_HYSTERESIS_KW,
    enabled: bool = True,
) -> AdvisoryDecision:
    """Recommend a bounded battery AC setpoint on the declared common grid boundary.

    The horizon is a constant-power energy check using configured usable capacity.
    Charging divides stored headroom by charge efficiency (default 1.0 for backwards
    compatibility). Discharging multiplies usable stored energy by discharge
    efficiency. Current battery output within ``direction_deadband_kw`` is treated
    as idle noise. Significant opposing current proposes a safe ``stop_battery``
    transition (0 kW) once net surplus/deficit exceeds ``reversal_hysteresis_kw``.
    """
    decision = _initial_decision(now, configuration_revision, enabled, max_age)
    if not enabled:
        return decision
    capacity, minimum, maximum, charge_limit, discharge_limit, efficiency, chg_eff = map(finite_decimal, (
        capacity_kwh, minimum_soc_percent, maximum_soc_percent, maximum_charge_kw,
        maximum_discharge_kw, discharge_efficiency, charge_efficiency,
    ))
    deadband = finite_decimal(direction_deadband_kw)
    hysteresis = finite_decimal(reversal_hysteresis_kw)
    if (not all(map(isfinite, (capacity, charge_limit, discharge_limit, deadband, hysteresis))) or capacity <= 0
            or not 0 <= minimum < maximum <= 100 or min(charge_limit, discharge_limit, deadband, hysteresis) < 0):
        raise ValueError("battery capacity, SOC bounds, deadband or power limits are invalid")
    if not (0 < efficiency <= 1 and 0 < chg_eff <= 1) or horizon <= timedelta() or max_input_skew < timedelta():
        raise ValueError("battery efficiency, horizon or input skew is invalid")
    guard = _guard_margin(guard_margin_kw)
    decision = replace(decision, guard_margin_kw=guard)
    readiness = assess_advisory_readiness(
        grid_power, battery_power, soc, strategy="battery", configuration_revision=configuration_revision,
        now=now, max_age=max_age, max_input_skew=max_input_skew,
    )
    if readiness.issues:
        issue = readiness.issues[0]
        return _unavailable(decision, AdvisoryReason(issue.code), issue.signal)
    assert battery_power is not None and battery_power.quantity is not None and battery_power.observed_at is not None
    assert soc is not None and soc.quantity is not None and soc.observed_at is not None
    grid, grid_observed_at = _grid_flow(
        grid_power, grid_polarity, configuration_revision=configuration_revision, now=now,
        max_age=max_age, max_input_skew=max_input_skew,
    )
    stamps = (grid_observed_at, battery_power.observed_at, soc.observed_at)
    battery = split_signed_flow(battery_power.quantity, battery_polarity)
    battery_kw = battery.outbound.value - battery.inbound.value
    soc_percent = soc.quantity.value
    decision = replace(decision, grid_import_kw=grid.inbound.value, grid_export_kw=grid.outbound.value,
                       battery_power_kw=battery_kw, soc_percent=soc_percent)
    if (battery.inbound.value > charge_limit + _POWER_TOLERANCE_KW
            or battery.outbound.value > discharge_limit + _POWER_TOLERANCE_KW):
        return _unavailable(decision, AdvisoryReason.INCOHERENT_MEASUREMENTS, SignalRole.BATTERY_POWER)
    decision = replace(decision, status=AdvisoryStatus.STANDBY, reason=AdvisoryReason.SOC_OUTSIDE_BOUNDS)
    if not minimum <= soc_percent <= maximum:
        return decision
    net_kw = grid.inbound.value - grid.outbound.value + battery_kw
    if abs(net_kw) <= guard:
        return replace(decision, reason=AdvisoryReason.WITHIN_GUARD_MARGIN)

    planning_end = decision.evaluated_at + horizon
    hours = TimeInterval(decision.evaluated_at, planning_end).duration_hours
    if net_kw < 0:
        action, reason = AdvisoryAction.CHARGE_BATTERY, AdvisoryReason.EXPORT_SURPLUS
        available_energy = capacity * (maximum - soc_percent) / 100 / chg_eff
        power_limit, direction = charge_limit, -1
    else:
        action, reason = AdvisoryAction.DISCHARGE_BATTERY, AdvisoryReason.IMPORT_DEFICIT
        available_energy = capacity * (soc_percent - minimum) / 100 * efficiency
        power_limit, direction = discharge_limit, 1
    if power_limit <= _POWER_TOLERANCE_KW:
        return replace(decision, reason=AdvisoryReason.BATTERY_POWER_LIMIT)
    energy_limit = available_energy / hours
    if energy_limit <= _POWER_TOLERANCE_KW:
        return replace(decision, reason=AdvisoryReason.SOC_LIMIT_REACHED)
    power_target = min(power_limit, energy_limit, abs(net_kw) - guard)
    if power_target <= _POWER_TOLERANCE_KW:
        return replace(decision, reason=AdvisoryReason.WITHIN_GUARD_MARGIN)
    signed_target = power_target * direction
    effective_battery_kw = Decimal(0) if abs(battery_kw) <= deadband else battery_kw
    if abs(signed_target - battery_kw) <= _POWER_TOLERANCE_KW:
        return replace(decision, reason=AdvisoryReason.BATTERY_AT_TARGET)
    valid_until = min(min(stamps) + max_age, planning_end)
    if signed_target * effective_battery_kw < 0:
        if abs(net_kw) - guard > hysteresis:
            return replace(
                decision, status=AdvisoryStatus.PROPOSED, reason=AdvisoryReason.BATTERY_DIRECTION_CHANGE,
                action=AdvisoryAction.STOP_BATTERY, proposed_kw=Decimal(0), valid_until=valid_until,
            )
        return replace(decision, reason=AdvisoryReason.BATTERY_DIRECTION_CHANGE)
    return replace(decision, status=AdvisoryStatus.PROPOSED, reason=reason, action=action,
                   proposed_kw=power_target, valid_until=valid_until)
