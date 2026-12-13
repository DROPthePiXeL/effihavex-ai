from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import unittest
from zoneinfo import ZoneInfo

from custom_components.effihavex_ai.ehx_core import TimeInterval, local_day
from custom_components.effihavex_ai.ehx_core.tariffs import (
    GridEnergy, PriceWindow, RoundingRule, SettlementRule, TariffSchedule, project_cost, settle,
)


class TariffTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 12, tzinfo=UTC)
        middle = self.start + timedelta(minutes=30)
        end = self.start + timedelta(hours=1)
        self.billing = TimeInterval(self.start, end)
        self.intervals = (TimeInterval(self.start, middle), TimeInterval(middle, end))
        self.schedule = TariffSchedule(
            "synthetic", "t1", self.start, "PLN",
            (PriceWindow(self.intervals[0], "0.61", "0.43"),
             PriceWindow(self.intervals[1], "-0.15", "-0.28")),
            "reference fixture",
        )
        self.rule = SettlementRule("billing", "r1", self.billing, "PLN", "1.25", "0.95")
        self.records = (
            GridEnergy(self.intervals[0], "1.25", "0.55"),
            GridEnergy(self.intervals[1], "0.75", "0.35"),
        )

    def test_reference_invoice_and_optimizer_share_rates(self):
        result = settle(self.schedule, self.rule, self.billing, self.records, as_of=self.start)
        self.assertEqual(Decimal("0.6500"), result.import_cost)
        self.assertEqual(Decimal("0.1385"), result.export_credit)
        self.assertEqual(Decimal("2.50"), result.peak_kw)
        self.assertEqual(Decimal("2.375"), result.demand_cost)
        self.assertEqual(Decimal("4.1365"), result.unrounded_total)
        self.assertEqual(Decimal("4.14"), result.amount_due)
        projection = project_cost(self.schedule, self.rule, self.billing, self.intervals, as_of=self.start)
        self.assertEqual(result.unrounded_total, projection.evaluate(self.records))
        self.assertEqual(Decimal("0.28"), projection.energy_coefficients[1][1])

    def test_unavailable_vintage_missing_data_and_price_change(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            settle(self.schedule, self.rule, self.billing, self.records,
                   as_of=self.start - timedelta(microseconds=1))
        with self.assertRaisesRegex(ValueError, "entire period"):
            settle(self.schedule, self.rule, self.billing, self.records[:1], as_of=self.start)
        with self.assertRaisesRegex(ValueError, "single tariff window"):
            settle(self.schedule, self.rule, self.billing, (GridEnergy(self.billing, 2, 0),),
                   as_of=self.start)
        with self.assertRaisesRegex(ValueError, "currencies"):
            settle(self.schedule, replace(self.rule, currency="EUR"), self.billing, self.records,
                   as_of=self.start)

    def test_local_days_include_actual_intervals_both_sides_of_dst(self):
        zone = ZoneInfo("Europe/Warsaw")
        for day, expected_hours in ((date(2026, 3, 29), 23), (date(2026, 10, 25), 25)):
            with self.subTest(day=day):
                billing = local_day(day, zone)
                price = replace(self.schedule, published_at=billing.start,
                                windows=(PriceWindow(billing, "1.30", "0"),))
                rule = replace(self.rule, effective=billing, fixed_charge=0, demand_rate=0)
                rows = (GridEnergy(billing, billing.duration_hours, 0),)
                result = settle(price, rule, billing, rows, as_of=billing.start)
                self.assertEqual(Decimal(expected_hours) * Decimal("1.30"), result.amount_due)
                self.assertEqual(Decimal(1), result.peak_kw)

    def test_contractual_rounding_variants(self):
        self.assertEqual(Decimal("1.23"), self.rule.round_amount(Decimal("1.225")))
        even = replace(self.rule, rounding=RoundingRule.HALF_EVEN)
        self.assertEqual(Decimal("1.22"), even.round_amount(Decimal("1.225")))

    def test_partial_projection_preserves_already_incurred_demand_peak(self):
        projection = project_cost(
            self.schedule, self.rule, self.billing, self.intervals,
            as_of=self.start, peak_floor_kw=Decimal("3.40"),
        )
        self.assertEqual(Decimal("3.40"), projection.components(self.records)[2])
        self.assertEqual(Decimal("4.9915"), projection.evaluate(self.records))
        with self.assertRaisesRegex(ValueError, "non-negative"):
            project_cost(
                self.schedule, self.rule, self.billing, self.intervals,
                as_of=self.start, peak_floor_kw=Decimal("-1"),
            )
