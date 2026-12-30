"""Reference invoice tests for the versioned Polish net-billing model."""

from datetime import date
from decimal import Decimal

from custom_components.effihavex_ai.ehx_core.polish_market import (
    DepositLot,
    IntervalFlow,
    NetBillingPolicy,
    PolishTariffComponents,
    ProsumerRegime,
    polish_public_holidays,
    settle_polish_net_billing,
)


def test_polish_holidays_include_fixed_movable_and_wigilia_2025():
    h2024 = polish_public_holidays(2024)
    h2026 = polish_public_holidays(2026)
    assert date(2024, 12, 24) not in h2024
    assert date(2026, 12, 24) in h2026
    assert date(2026, 5, 3) in h2026
    assert date(2026, 4, 6) in h2026  # Easter Monday 2026


def test_polish_net_billing_separates_non_offsettable_charges_and_handles_negative_rce():
    policy = NetBillingPolicy(
        regime=ProsumerRegime.RCE_HOURLY,
        effective_from=date(2024, 7, 1),
        deposit_multiplier=Decimal("1.23"),
        deposit_expiry_months=12,
        max_refund_fraction=Decimal("0.20"),
        vat_rate=Decimal("0.23"),
    )
    flows = (
        IntervalFlow(
            date(2026, 6, 1), Decimal("100"), Decimal("200"),
            PolishTariffComponents(
                import_commodity_pln_per_kwh=Decimal("0.50"),
                variable_distribution_pln_per_kwh=Decimal("0.30"),
                fixed_monthly_pln=Decimal("20.00"),
                capacity_charge_pln_per_kwh=Decimal("0.10"),
                excise_pln_per_kwh=Decimal("0.005"),
                export_rce_pln_per_kwh=Decimal("0.40"),
            ),
        ),
        # Negative RCE hour yields 0 credit under default protective policy
        IntervalFlow(
            date(2026, 6, 2), Decimal("0"), Decimal("50"),
            PolishTariffComponents(
                import_commodity_pln_per_kwh=Decimal("0.50"),
                variable_distribution_pln_per_kwh=Decimal("0.30"),
                export_rce_pln_per_kwh=Decimal("-0.10"),
            ),
        ),
    )
    expired_lot = DepositLot(date(2025, 1, 1), Decimal("15.00"))
    invoice = settle_polish_net_billing(flows, policy, opening_deposit_lots=(expired_lot,))
    assert invoice.import_commodity_pln == Decimal("50.00")
    assert invoice.variable_distribution_pln == Decimal("30.00")
    assert invoice.fixed_and_capacity_pln == Decimal("30.00")
    assert invoice.export_valuation_pln == Decimal("98.40")  # 200 * 0.40 * 1.23
    assert invoice.deposit_expired_pln == Decimal("15.00")
    assert invoice.deposit_applied_pln == Decimal("61.50")  # 50 * 1.23
    assert invoice.deposit_remaining_pln == Decimal("36.90")
    assert invoice.refundable_surplus_pln == Decimal("7.38")
    # Distribution, fixed, capacity, excise + VAT remain payable!
    assert invoice.payable_invoice_pln > Decimal("70.00")


def test_versioned_statutory_presets_2024_vs_2025():
    pre = NetBillingPolicy.poland_rce_2024_pre_amendment()
    rce25 = NetBillingPolicy.poland_rce_2025()
    rcem25 = NetBillingPolicy.poland_rcem_2025()

    assert pre.effective_from == date(2024, 7, 1)
    assert pre.deposit_multiplier == Decimal("1.00")
    assert pre.max_refund_fraction == Decimal("0.20")
    assert pre.zero_export_value_on_negative_price is True
    assert pre.verification_status == "statutory_verified_indicative"

    assert rce25.effective_from == date(2025, 2, 1)
    assert rce25.deposit_multiplier == Decimal("1.23")
    assert rce25.max_refund_fraction == Decimal("0.30")
    assert rce25.resolution_minutes == 15
    assert "Dz.U. 2024 poz. 1847" in rce25.legal_basis

    assert rcem25.effective_from == date(2025, 2, 1)
    assert rcem25.deposit_multiplier == Decimal("1.23")
    assert rcem25.max_refund_fraction == Decimal("0.20")
    assert rcem25.zero_export_value_on_negative_price is False

    # Verify conservative base vs multiplied refund reporting.
    flow = (
        IntervalFlow(
            date(2026, 6, 1), Decimal("50"), Decimal("200"),
            PolishTariffComponents(
                import_commodity_pln_per_kwh=Decimal("0.50"),
                variable_distribution_pln_per_kwh=Decimal("0.30"),
                export_rce_pln_per_kwh=Decimal("0.50"),
            ),
        ),
    )
    inv = settle_polish_net_billing(flow, rce25)
    assert inv.export_valuation_pln == Decimal("123.00")
    assert inv.deposit_applied_pln == Decimal("30.75")  # 25 * 1.23
    assert inv.deposit_remaining_pln == Decimal("92.25")  # 75 * 1.23
    assert inv.refundable_surplus_pln == Decimal("27.68")  # 92.25 * 0.30
    assert inv.refundable_surplus_conservative_base_pln == Decimal("22.50")  # 75 * 0.30
    assert inv.verification_status == "statutory_verified_indicative"
    assert "art. 4 ust. 11a" in inv.legal_basis
