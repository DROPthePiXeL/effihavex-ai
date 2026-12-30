"""Meter-based, retrospective What If comparisons. Never issue dispatch requests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import Decimal, localcontext
import re
from time import monotonic

from .electrical import BatteryModel, ElectricalInput, advance_electrical
from .polish_market import IntervalFlow, NetBillingPolicy, PolishTariffComponents, settle_polish_net_billing
from .tariff_profiles import PriceSourceMode, TariffCatalog, TariffProfile
from .tariffs import GridEnergy, PriceWindow, SettlementRule, TARIFF_DECIMAL_PRECISION, TariffSchedule, settle
from .temporal import TimeInterval, as_utc

_HOUR = timedelta(hours=1)
_ZERO = Decimal(0)
_MAX_SCENARIOS = 4


class ScenarioUnavailable(ValueError):
    """Report a specific, expected input gap without exposing any raw data."""


def _number(value: str, high: int, low: int = 0) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,10}(?:\.[0-9]{1,4})?", value):
        raise ValueError("invalid number")
    result = Decimal(value)
    if not low <= result <= high:
        raise ValueError("number out of range")
    return result


def _integer(value: int, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid integer")
    return value


def _text(value: Decimal) -> str:
    return format(value.normalize(), "f") if value else "0"


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    profile_id: str
    pv_scale: Decimal = Decimal(1)
    inverter_kw: Decimal = _ZERO
    capacity_kwh: Decimal = _ZERO
    battery_kw: Decimal = _ZERO
    efficiency_pct: Decimal = Decimal(95)
    ev_kw: Decimal = _ZERO
    ev_start: int = 0
    ev_hours: int = 1
    heat_delta_kw: Decimal = _ZERO
    shift_hours: int = 0
    investment: Decimal = _ZERO
    efficiency_mode: str = "one_way"  # "one_way" | "round_trip"
    grid_arbitrage: bool = False
    polish_net_billing: str | None = None  # None | "rce_2024" | "rcem_legacy"
    battery_wear_pln_per_kwh: Decimal = _ZERO

    @classmethod
    def parse(cls, raw: dict) -> Scenario:
        allowed = set(cls.__dataclass_fields__)
        required = allowed - {"efficiency_mode", "grid_arbitrage", "polish_net_billing", "battery_wear_pln_per_kwh"}
        if not isinstance(raw, dict) or not required <= set(raw) <= allowed:
            raise ValueError("invalid scenario fields")
        name, profile = raw["name"], raw["profile_id"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 64 or not name.strip() or not name.isprintable()
                or not isinstance(profile, str) or not 1 <= len(profile) <= 32):
            raise ValueError("invalid name or tariff")
        capacity = _number(raw["capacity_kwh"], 100000)
        power = _number(raw["battery_kw"], 10000)
        if bool(capacity) != bool(power):
            raise ValueError("capacity and battery power must both be positive or both zero")
        eff_mode = raw.get("efficiency_mode", "one_way")
        if eff_mode not in ("one_way", "round_trip"):
            raise ValueError("efficiency_mode must be 'one_way' or 'round_trip'")
        arbitrage = raw.get("grid_arbitrage", False)
        if type(arbitrage) is not bool:
            raise ValueError("grid_arbitrage must be boolean")
        net_billing = raw.get("polish_net_billing")
        if net_billing is not None and net_billing not in ("rce_2024", "rcem_legacy"):
            raise ValueError("polish_net_billing must be None, 'rce_2024' or 'rcem_legacy'")
        wear_raw = raw.get("battery_wear_pln_per_kwh", "0")
        wear = _number(str(wear_raw), 100)
        return cls(
            name.strip(), profile, _number(raw["pv_scale"], 100), _number(raw["inverter_kw"], 10000),
            capacity, power, _number(raw["efficiency_pct"], 100, 1),
            _number(raw["ev_kw"], 10000), _integer(raw["ev_start"], 0, 23), _integer(raw["ev_hours"], 1, 24),
            _number(raw["heat_delta_kw"], 10000, -10000), _integer(raw["shift_hours"], -23, 23),
            _number(raw["investment"], 1000000000), eff_mode, arbitrage, net_billing, wear,
        )


@dataclass(frozen=True, slots=True)
class Comparison:
    days: int  # 0 selects the previous full UTC calendar year
    without_pv: bool
    reference_pv: tuple[Decimal, ...]
    scenarios: tuple[Scenario, ...]

    @classmethod
    def parse(cls, raw: dict) -> Comparison:
        if not isinstance(raw, dict) or set(raw) != {"days", "without_pv", "reference_pv", "scenarios"}:
            raise ValueError("invalid comparison fields")
        pv, scenarios, absent = raw["reference_pv"], raw["scenarios"], raw["without_pv"]
        if (type(absent) is not bool or not isinstance(pv, list) or len(pv) not in (0, 24)
                or (pv and not absent) or not isinstance(scenarios, list) or not 1 <= len(scenarios) <= _MAX_SCENARIOS):
            raise ValueError("invalid comparison")
        variants = tuple(Scenario.parse(item) for item in scenarios)
        if len({s.name.casefold() for s in variants}) != len(variants):
            raise ValueError("each scenario must have a unique name")
        return cls(_integer(raw["days"], 0, 14), absent, tuple(_number(x, 10000) for x in pv), variants)

    def period(self, now: datetime) -> TimeInterval:
        end = as_utc(now).replace(hour=0, minute=0, second=0, microsecond=0)
        if self.days:
            return TimeInterval(end - timedelta(days=self.days), end)
        end = end.replace(month=1, day=1)
        return TimeInterval(end.replace(year=end.year - 1), end)


def _cost(
    profile: TariffProfile, period: TimeInterval, rows: list[GridEnergy], published_at: datetime,
    as_of: datetime, revision: str, deadline: float,
) -> Decimal:
    """Apply the saved calendar as an explicit assumption, with hourly average power."""
    windows, split = [], []
    selected = None
    for row in rows:
        at = row.interval.start
        while at < row.interval.end:
            if selected is None or selected.next_boundary == at:
                if monotonic() > deadline:
                    raise ScenarioUnavailable("deadline")
                selected = profile.resolve_prices(at)
            end = min(row.interval.end, selected.next_boundary or row.interval.end)
            if end <= at or len(split) >= 28000:
                raise ScenarioUnavailable("rate_limit")
            span = TimeInterval(at, end)
            rates = []
            for price, kwh in ((selected.import_price, row.import_kwh), (selected.export_price, row.export_kwh)):
                if price.mode is not PriceSourceMode.MANUAL and kwh:
                    raise ScenarioUnavailable("price_gap")
                # A missing opposite-direction rate is immaterial only for exactly zero flow.
                rates.append(price.value if price.mode is PriceSourceMode.MANUAL else _ZERO)
            windows.append(PriceWindow(span, *rates))
            split.append(GridEnergy(span, row.import_kwh * span.duration_hours, row.export_kwh * span.duration_hours))
            at = end
    tariff = TariffSchedule(profile.id, revision, published_at, profile.currency, tuple(windows), "what_if_calendar")
    rule = SettlementRule("energy_only", revision, period, profile.currency)
    return settle(tariff, rule, period, tuple(split), as_of=as_of).unrounded_total


def _replay(
    scenario: Scenario, period: TimeInterval, base: tuple[Decimal, ...], profile_pv: tuple[Decimal, ...], deadline: float,
    *, zone: tzinfo = UTC, profile: TariffProfile | None = None,
) -> tuple[list[GridEnergy], dict]:
    """Hold each hourly mean constant with causal forward-only load shifting and explicit efficiency mode."""
    from math import sqrt

    raw_eff = float(scenario.efficiency_pct / 100)
    one_way_eff = sqrt(raw_eff) if scenario.efficiency_mode == "round_trip" else raw_eff
    limit = float(scenario.battery_kw)
    battery = BatteryModel(float(scenario.capacity_kwh), limit, limit, one_way_eff, one_way_eff) if limit else None
    stored = 0.0
    production = consumption = imports = exports = losses = clipped = throughput = _ZERO
    rows = []
    # Causal forward-only shift buffer (energy cannot travel backward in time).
    n = len(base)
    shifted_base = list(base)
    if scenario.shift_hours != 0:
        shift = scenario.shift_hours
        if shift < 0:
            raise ScenarioUnavailable("non_causal_shift")
        shifted_base = [Decimal(0)] * n
        for idx, value in enumerate(base):
            target = min(n - 1, idx + shift)
            shifted_base[target] += value
    arbitrage_low: Decimal | None = None
    arbitrage_high: Decimal | None = None
    if scenario.grid_arbitrage and profile is not None:
        sample_rates = []
        for idx in range(min(24, n)):
            sel = profile.resolve_prices(period.start + idx * _HOUR)
            if sel.import_price.mode is PriceSourceMode.MANUAL:
                sample_rates.append(sel.import_price.value)
        if len(sample_rates) >= 2:
            arbitrage_low = min(sample_rates)
            arbitrage_high = max(sample_rates)

    for i in range(n):
        if i % 96 == 0 and monotonic() > deadline:
            raise ScenarioUnavailable("deadline")
        start = period.start + i * _HOUR
        interval = TimeInterval(start, start + _HOUR)
        load = shifted_base[i] + scenario.heat_delta_kw
        if load < 0:
            raise ScenarioUnavailable("negative_load")
        local_hour = start.astimezone(zone).hour
        if (local_hour - scenario.ev_start) % 24 < scenario.ev_hours:
            load += scenario.ev_kw
        gross = profile_pv[i % len(profile_pv)] * scenario.pv_scale
        pv = min(gross, scenario.inverter_kw) if scenario.inverter_kw else gross
        clipped += gross - pv
        production += pv
        consumption += load
        if battery is not None:
            charge_req = float(max(_ZERO, pv - load))
            discharge_req = float(max(_ZERO, load - pv))
            grid_import_limit = float(load)
            if scenario.grid_arbitrage and profile is not None and arbitrage_low is not None and arbitrage_high is not None:
                sel = profile.resolve_prices(start)
                if sel.import_price.mode is PriceSourceMode.MANUAL:
                    rate = sel.import_price.value
                    # Only charge from grid if spread beats round-trip efficiency loss.
                    rt_eff = Decimal(str(one_way_eff * one_way_eff))
                    if rate == arbitrage_low and arbitrage_low < arbitrage_high * rt_eff:
                        charge_req = limit
                        discharge_req = 0.0
                        grid_import_limit = float(load) + charge_req
            step = advance_electrical(battery, stored, ElectricalInput(
                interval, float(pv), float(load), grid_import_limit, float(pv),
                battery_charge_kw=charge_req, battery_discharge_kw=discharge_req,
            ))
            stored = step.stored_kwh
            losses += Decimal(str(step.battery_loss_kwh))
            throughput += Decimal(str(step.charge_kwh + step.discharge_kwh))
            incoming, outgoing = Decimal(str(step.grid_import_kwh)), Decimal(str(step.grid_export_kwh))
        else:
            incoming, outgoing = max(_ZERO, load - pv), max(_ZERO, pv - load)
        rows.append(GridEnergy(interval, incoming, outgoing))
        imports += incoming
        exports += outgoing
    residual = production + imports - consumption - exports - losses - Decimal(str(stored))
    if abs(residual) > max(Decimal(1), production + imports) * Decimal("1e-10"):
        raise ArithmeticError("inconsistent modeled energy balance")
    return rows, {
        "name": scenario.name, "load_kwh": _text(consumption), "pv_kwh": _text(production),
        "import_kwh": _text(imports), "export_kwh": _text(exports), "clipped_kwh": _text(clipped),
        "loss_kwh": _text(losses), "stored_kwh": _text(Decimal(str(stored))),
        "throughput_kwh": _text(throughput),
        "wear_cost": _text(throughput * scenario.battery_wear_pln_per_kwh),
        "efficiency_mode": scenario.efficiency_mode,
        "self_consumption_pct": _text(100 * (production - exports) / production) if production else None,
        "self_sufficiency_pct": _text(100 * (consumption - imports) / consumption) if consumption else None,
    }


def compare(
    request: Comparison, catalog: TariffCatalog, published_at: datetime, as_of: datetime,
    base: tuple[Decimal, ...], pv: tuple[Decimal, ...], deadline: float,
) -> dict:
    """Only price complete common samples. Annual results require a whole measured year."""
    period = request.period(as_of)
    count = period.duration // _HOUR
    if (len(base) != count or len(pv) != (0 if request.without_pv else count)
            or any(not x.is_finite() or not 0 <= x <= 1_000_000 for x in (*base, *pv))):
        raise ScenarioUnavailable("history_gap")
    active = catalog.active_profile
    profiles = {profile.id: profile for profile in catalog.profiles}
    if active is None or published_at > as_of:
        raise ScenarioUnavailable("tariff_profile")
    revision = catalog.revision
    output = []
    with localcontext(prec=TARIFF_DECIMAL_PRECISION):
        for index, scenario in enumerate((Scenario(active.name, active.id), *request.scenarios)):
            profile = profiles.get(scenario.profile_id)
            if profile is None or profile.currency != active.currency:
                raise ScenarioUnavailable("tariff_profile")
            source = pv or (request.reference_pv if index and request.reference_pv else (_ZERO,))
            rows, summary = _replay(scenario, period, base, source, deadline, profile=profile)
            cost = _cost(profile, period, rows, published_at, as_of, revision, deadline)
            cost += Decimal(summary["wear_cost"])
            net_billing_summary = None
            if scenario.polish_net_billing and profile.currency == "PLN":
                policy = (
                    NetBillingPolicy.poland_rce_2024()
                    if scenario.polish_net_billing == "rce_2024"
                    else NetBillingPolicy.poland_rcem_legacy()
                )
                flows = []
                for row in rows:
                    sel = profile.resolve_prices(row.interval.start)
                    imp_rate = sel.import_price.value if sel.import_price.mode is PriceSourceMode.MANUAL else _ZERO
                    exp_rate = sel.export_price.value if sel.export_price.mode is PriceSourceMode.MANUAL else _ZERO
                    flows.append(IntervalFlow(
                        row.interval.start.date(), row.import_kwh, row.export_kwh,
                        PolishTariffComponents(imp_rate, _ZERO, export_rce_pln_per_kwh=exp_rate),
                    ))
                inv = settle_polish_net_billing(tuple(flows), policy)
                net_billing_summary = {
                    "regime": inv.regime.value,
                    "payable_invoice_pln": str(inv.payable_invoice_pln),
                    "export_valuation_pln": str(inv.export_valuation_pln),
                    "deposit_applied_pln": str(inv.deposit_applied_pln),
                    "deposit_remaining_pln": str(inv.deposit_remaining_pln),
                    "refundable_surplus_pln": str(inv.refundable_surplus_pln),
                    "disclaimer": inv.disclaimer,
                }
            if not index:
                reference_cost = cost
            saving = reference_cost - cost
            payback = (scenario.investment / saving if request.days == 0 and scenario.investment and saving > 0 else None)
            output.append({
                **summary, "profile": profile.name, "cost": _text(cost), "difference": _text(saving),
                "payback_years": _text(payback) if payback is not None else None,
                "polish_net_billing": net_billing_summary,
            })
    return {
        "schema_version": 1, "source": "recorder_hourly_mean", "benefit_type": "modeled",
        "start": period.start.isoformat(), "end": period.end.isoformat(), "annual": request.days == 0,
        "hours": count, "currency": active.currency, "tariff_revision": revision,
        "tariff_saved_at": published_at.isoformat(), "results": output,
    }
