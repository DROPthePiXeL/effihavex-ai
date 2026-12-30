"""Versioned Polish electricity market and prosumer net-billing settlement model.

NOTE: Regulatory parameters (e.g., RCE vs RCEm regime, 1.23 credit multiplier,
12-month deposit expiry, 20% refund cap, VAT, capacity fee) are explicitly
configurable in ``NetBillingPolicy`` and stamped with source/effective date.
Verify supplier-specific tariffs and current Polish legislation (Ustawa o OZE)
before relying on modeled amounts for binding financial decisions.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from enum import StrEnum

from .engineering import finite_decimal

_TWO_PLACES = Decimal("0.01")
_ZERO = Decimal(0)


def _easter_sunday(year: int) -> date:
    """Computus (Anonymous Gregorian algorithm) for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def polish_public_holidays(year: int) -> frozenset[date]:
    """Statutory Polish public holidays for ``year`` (includes 2025+ Wigilia note)."""
    easter = _easter_sunday(year)
    holidays = {
        date(year, 1, 1),    # New Year
        date(year, 1, 6),    # Epiphany
        easter,              # Easter Sunday
        easter + timedelta(days=1),   # Easter Monday
        date(year, 5, 1),    # Labour Day
        date(year, 5, 3),    # Constitution Day
        easter + timedelta(days=49),  # Pentecost
        easter + timedelta(days=60),  # Corpus Christi
        date(year, 8, 15),   # Assumption of Mary
        date(year, 11, 1),   # All Saints' Day
        date(year, 11, 11),  # Independence Day
        date(year, 12, 25),  # Christmas Day
        date(year, 12, 26),  # Second Day of Christmas
    }
    if year >= 2025:
        holidays.add(date(year, 12, 24))  # Christmas Eve (effective from 2025)
    return frozenset(holidays)


class ProsumerRegime(StrEnum):
    RCE_HOURLY = "rce_hourly"
    RCEM_MONTHLY = "rcem_monthly"
    NET_METERING_LEGACY = "net_metering_legacy"
    NONE = "none"


_LEGAL_BASIS_OZE = (
    "Ustawa o OZE (Dz.U. 2015 poz. 478 z późn. zm.; nowelizacja Dz.U. 2024 poz. 1847; t.j. Dz.U. 2026 poz. 68)"
)


@dataclass(frozen=True, slots=True)
class NetBillingPolicy:
    """Explicit, versioned prosumer deposit policy (never assumes universal legal constants)."""

    regime: ProsumerRegime
    effective_from: date
    deposit_multiplier: Decimal = Decimal("1.23")
    deposit_expiry_months: int = 12
    max_refund_fraction: Decimal = Decimal("0.20")
    vat_rate: Decimal = Decimal("0.23")
    zero_export_value_on_negative_price: bool = True
    resolution_minutes: int = 60
    legal_basis: str = "unverified_custom_policy"
    verification_status: str = "unverified_custom"
    policy_note: str = "Verify against current Ustawa o OZE and supplier contract"

    @classmethod
    def poland_rce_2024_pre_amendment(cls) -> "NetBillingPolicy":
        """Historical RCE preset (2024-07-01 to 2025-01-31, prior to 1.23x/30% amendment)."""
        return cls(
            regime=ProsumerRegime.RCE_HOURLY,
            effective_from=date(2024, 7, 1),
            deposit_multiplier=Decimal("1.00"),
            deposit_expiry_months=12,
            max_refund_fraction=Decimal("0.20"),
            vat_rate=Decimal("0.23"),
            zero_export_value_on_negative_price=True,
            resolution_minutes=60,
            legal_basis=f"{_LEGAL_BASIS_OZE}; art. 4b ust. 2 (ceny ujemne -> 0 zł)",
            verification_status="statutory_verified_indicative",
            policy_note="Pre-amendment RCE (1.00x, 12m FIFO, 20% refund cap, negative RCE floored to 0). Historical baseline.",
        )

    @classmethod
    def poland_rce_2025(cls, *, resolution_minutes: int = 15) -> "NetBillingPolicy":
        """Current RCE preset from 2025-02-01 (15-min settlement from 2025-10-01)."""
        if resolution_minutes not in (15, 60):
            raise ValueError("RCE resolution_minutes must be 15 or 60")
        return cls(
            regime=ProsumerRegime.RCE_HOURLY,
            effective_from=date(2025, 2, 1),
            deposit_multiplier=Decimal("1.23"),
            deposit_expiry_months=12,
            max_refund_fraction=Decimal("0.30"),
            vat_rate=Decimal("0.23"),
            zero_export_value_on_negative_price=True,
            resolution_minutes=resolution_minutes,
            legal_basis=f"{_LEGAL_BASIS_OZE}; art. 4c ust. 4 (1.23x), art. 4 ust. 11a (30%), art. 4b ust. 2 (0 zł)",
            verification_status="statutory_verified_indicative",
            policy_note="Post-amendment RCE (1.23x, 12m FIFO, 30% cap, negative RCE -> 0 zł). Verify supplier refund basis (base vs 1.23x).",
        )

    @classmethod
    def poland_rcem_2025(cls) -> "NetBillingPolicy":
        """Current RCEm preset from 2025-02-01 (installations connected <= 2024-06-30)."""
        return cls(
            regime=ProsumerRegime.RCEM_MONTHLY,
            effective_from=date(2025, 2, 1),
            deposit_multiplier=Decimal("1.23"),
            deposit_expiry_months=12,
            max_refund_fraction=Decimal("0.20"),
            vat_rate=Decimal("0.23"),
            zero_export_value_on_negative_price=False,
            resolution_minutes=60,
            legal_basis=f"{_LEGAL_BASIS_OZE}; art. 4c ust. 4 (1.23x), art. 4 ust. 11a (20%)",
            verification_status="statutory_verified_indicative",
            policy_note="Post-amendment RCEm (1.23x, 12m FIFO, 20% cap, monthly weighted price). Verify supplier contract.",
        )

    @classmethod
    def poland_rce_2024(cls) -> "NetBillingPolicy":
        """Backwards-compatible alias for post-amendment RCE (effective 2025-02-01)."""
        return cls.poland_rce_2025(resolution_minutes=60)

    @classmethod
    def poland_rcem_legacy(cls) -> "NetBillingPolicy":
        """Backwards-compatible alias for post-amendment RCEm (<= 2024-06-30 installations)."""
        return cls.poland_rcem_2025()

    def __post_init__(self) -> None:
        mult = finite_decimal(self.deposit_multiplier)
        refund = finite_decimal(self.max_refund_fraction)
        vat = finite_decimal(self.vat_rate)
        if mult <= 0 or not 0 <= refund <= 1 or not 0 <= vat <= 1:
            raise ValueError("invalid net-billing policy multiplier, refund cap or VAT")
        if type(self.deposit_expiry_months) is not int or not 1 <= self.deposit_expiry_months <= 60:
            raise ValueError("deposit_expiry_months must be within [1, 60]")
        if self.resolution_minutes not in (15, 60):
            raise ValueError("resolution_minutes must be 15 or 60")
        object.__setattr__(self, "regime", ProsumerRegime(self.regime))
        object.__setattr__(self, "deposit_multiplier", mult)
        object.__setattr__(self, "max_refund_fraction", refund)
        object.__setattr__(self, "vat_rate", vat)


@dataclass(frozen=True, slots=True)
class PolishTariffComponents:
    """Separate commodity, variable distribution, fixed, capacity, and tax charges (PLN net)."""

    import_commodity_pln_per_kwh: Decimal
    variable_distribution_pln_per_kwh: Decimal
    fixed_monthly_pln: Decimal = _ZERO
    capacity_charge_pln_per_kwh: Decimal = _ZERO
    excise_pln_per_kwh: Decimal = Decimal("0.005")
    export_rce_pln_per_kwh: Decimal = _ZERO


@dataclass(frozen=True, slots=True)
class IntervalFlow:
    start_date: date
    import_kwh: Decimal
    export_kwh: Decimal
    tariff: PolishTariffComponents


@dataclass(frozen=True, slots=True)
class DepositLot:
    earned_on: date
    amount_pln: Decimal


@dataclass(frozen=True, slots=True)
class PolishInvoiceBreakdown:
    """Seven distinct financial line items for transparent homeowner & audit reporting."""

    import_commodity_pln: Decimal
    variable_distribution_pln: Decimal
    fixed_and_capacity_pln: Decimal
    taxes_and_vat_pln: Decimal
    export_valuation_pln: Decimal
    deposit_applied_pln: Decimal
    deposit_expired_pln: Decimal
    deposit_remaining_pln: Decimal
    refundable_surplus_pln: Decimal
    payable_invoice_pln: Decimal
    regime: ProsumerRegime
    effective_from: date
    disclaimer: str
    refundable_surplus_conservative_base_pln: Decimal = _ZERO
    legal_basis: str = "unverified_custom_policy"
    verification_status: str = "unverified_custom"


def _money(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _months_ago(ref: date, months: int) -> date:
    year = ref.year - (months // 12)
    month = ref.month - (months % 12)
    if month <= 0:
        year -= 1
        month += 12
    day = min(ref.day, 28)
    return date(year, month, day)


def settle_polish_net_billing(
    flows: tuple[IntervalFlow, ...],
    policy: NetBillingPolicy,
    *,
    opening_deposit_lots: tuple[DepositLot, ...] = (),
) -> PolishInvoiceBreakdown:
    """Settle Polish prosumer billing separating non-offsettable distribution, fixed, and taxes.

    Uses FIFO deposit consumption, expires lots older than ``policy.deposit_expiry_months``,
    and applies ``policy.deposit_multiplier`` to exported energy credits.
    """
    with localcontext(prec=28):
        commodity = Decimal(0)
        var_dist = Decimal(0)
        capacity = Decimal(0)
        excise = Decimal(0)
        fixed = max((f.tariff.fixed_monthly_pln for f in flows), default=_ZERO)
        export_val = Decimal(0)
        expired_total = Decimal(0)
        deposit_lots: deque[tuple[date, Decimal, Decimal]] = deque(
            (lot.earned_on, max(_ZERO, finite_decimal(lot.amount_pln)), max(_ZERO, finite_decimal(lot.amount_pln)))
            for lot in sorted(opening_deposit_lots, key=lambda item: item.earned_on)
        )

        for row in flows:
            imp = finite_decimal(row.import_kwh)
            exp = finite_decimal(row.export_kwh)
            if imp < 0 or exp < 0:
                raise ValueError("directional energy flows must be non-negative")
            t = row.tariff
            commodity += imp * finite_decimal(t.import_commodity_pln_per_kwh)
            var_dist += imp * finite_decimal(t.variable_distribution_pln_per_kwh)
            capacity += imp * finite_decimal(t.capacity_charge_pln_per_kwh)
            excise += imp * finite_decimal(t.excise_pln_per_kwh)

            rce = finite_decimal(t.export_rce_pln_per_kwh)
            if policy.zero_export_value_on_negative_price and rce < 0:
                base_val = _ZERO
                credited = _ZERO
            else:
                base_val = exp * rce
                credited = base_val * policy.deposit_multiplier
            if policy.regime is not ProsumerRegime.NONE and credited > 0:
                export_val += credited
                deposit_lots.append((row.start_date, credited, max(_ZERO, base_val)))

            # Expire FIFO lots older than policy window.
            cutoff = _months_ago(row.start_date, policy.deposit_expiry_months)
            while deposit_lots and deposit_lots[0][0] < cutoff:
                _, amt, _ = deposit_lots.popleft()
                expired_total += amt

        # Commodity + VAT is offsettable by prosumer deposit; distribution, capacity & fixed stay payable.
        commodity_gross = commodity * (Decimal(1) + policy.vat_rate)
        applied = _ZERO
        remaining_need = max(_ZERO, commodity_gross)
        while deposit_lots and remaining_need > 0:
            lot_date, lot_amt, lot_base = deposit_lots.popleft()
            used = min(lot_amt, remaining_need)
            ratio = (lot_amt - used) / lot_amt if lot_amt > 0 else _ZERO
            applied += used
            remaining_need -= used
            leftover = lot_amt - used
            if leftover > 0:
                deposit_lots.appendleft((lot_date, leftover, lot_base * ratio))

        remaining_deposit = sum((amt for _, amt, _ in deposit_lots), _ZERO)
        remaining_base = sum((base for _, _, base in deposit_lots), _ZERO)
        refundable = remaining_deposit * policy.max_refund_fraction
        refundable_base = min(remaining_deposit, remaining_base * policy.max_refund_fraction)
        net_subtotal = commodity + var_dist + capacity + excise + fixed
        vat_amount = net_subtotal * policy.vat_rate
        gross_total = net_subtotal + vat_amount
        payable = max(_ZERO, gross_total - applied)

        return PolishInvoiceBreakdown(
            import_commodity_pln=_money(commodity),
            variable_distribution_pln=_money(var_dist),
            fixed_and_capacity_pln=_money(fixed + capacity),
            taxes_and_vat_pln=_money(excise + vat_amount),
            export_valuation_pln=_money(export_val),
            deposit_applied_pln=_money(applied),
            deposit_expired_pln=_money(expired_total),
            deposit_remaining_pln=_money(remaining_deposit),
            refundable_surplus_pln=_money(refundable),
            payable_invoice_pln=_money(payable),
            regime=policy.regime,
            effective_from=policy.effective_from,
            disclaimer=policy.policy_note,
            refundable_surplus_conservative_base_pln=_money(refundable_base),
            legal_basis=policy.legal_basis,
            verification_status=policy.verification_status,
        )
