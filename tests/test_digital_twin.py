from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import sin
from random import Random
import unittest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from ehx_worker.digital_twin import BatteryModel, ElectricalInput, advance_electrical, simulate_electrical


START = datetime(2026, 12, 12, tzinfo=UTC)
STEP = timedelta(minutes=15)
BATTERY = BatteryModel(10, 4, 5, 0.90, 0.80, 2)


class DigitalTwinTests(unittest.TestCase):
    def test_energy_accounting_for_charge_discharge_and_outage(self):
        initial = ElectricalInput(TimeInterval(START, START + STEP), 4, 2, 0, 0, battery_charge_kw=4)
        charged = advance_electrical(BATTERY, 5, initial)
        self.assertAlmostEqual(0.5, charged.charge_kwh)
        self.assertAlmostEqual(5.45, charged.stored_kwh)
        self.assertAlmostEqual(0.05, charged.battery_loss_kwh)
        outage = replace(initial, pv_kw=0, load_kw=10, battery_charge_kw=0, battery_discharge_kw=10)
        discharged = advance_electrical(BATTERY, charged.stored_kwh, outage)
        self.assertAlmostEqual(1.25, discharged.discharge_kwh)
        self.assertAlmostEqual(1.25, discharged.unserved_kwh)
        self.assertAlmostEqual(3.8875, discharged.stored_kwh)
        self.assertAlmostEqual(0.3125, discharged.battery_loss_kwh)
        self.assertAlmostEqual(0, discharged.bus_residual_kwh)

    def test_floor_ceiling_zero_export_and_grid_caps(self):
        initial = ElectricalInput(TimeInterval(START, START + STEP), 6, 1, 0, 0, battery_charge_kw=4)
        charged = advance_electrical(BATTERY, 9.9, initial)
        self.assertAlmostEqual(10, charged.stored_kwh)
        self.assertEqual(0, charged.grid_export_kwh)
        self.assertAlmostEqual(1.25 - (0.1 / 0.9), charged.curtailed_kwh)
        requested = replace(initial, pv_kw=0, load_kw=10, grid_import_limit_kw=3,
                            battery_charge_kw=0, battery_discharge_kw=5)
        discharged = advance_electrical(BATTERY, 2.1, requested)
        self.assertAlmostEqual(2, discharged.stored_kwh)
        self.assertAlmostEqual(0.75, discharged.grid_import_kwh)
        self.assertAlmostEqual(0.08, discharged.discharge_kwh)
        reserve_deficit = advance_electrical(BATTERY, 1.5, requested)
        self.assertEqual(0, reserve_deficit.discharge_kwh)
        self.assertEqual(1.5, reserve_deficit.stored_kwh)
        with self.assertRaises(ValueError):
            advance_electrical(BATTERY, 10.1, initial)
        with self.assertRaises(ValueError):
            replace(initial, pv_kw=float("nan"))

    def test_seven_day_synthetic_trace_is_reproducible_and_conserves_energy(self):
        rng = Random(4589)
        inputs = []
        for slot in range(7 * 96):
            start = START + slot * STEP
            pv = 5 * max(0, sin((slot % 96 - 24) / 96 * 6.283185307179586))
            load = 0.75 + 2 * rng.random()
            outage = 270 <= slot < 289
            inputs.append(ElectricalInput(
                TimeInterval(start, start + STEP), pv, load, 0 if outage else 4,
                0 if outage else 2, max(0, pv - load), max(0, load - pv),
            ))
        steps = simulate_electrical(BATTERY, 5, tuple(inputs))
        self.assertEqual(steps, simulate_electrical(BATTERY, 5, tuple(inputs)))
        self.assertEqual(672, len(steps))
        self.assertAlmostEqual(0, sum(row.bus_residual_kwh for row in steps), delta=1e-9)
        self.assertGreater(sum(row.unserved_kwh for row in steps), 0)
        self.assertGreater(sum(row.battery_loss_kwh for row in steps), 0)
        self.assertTrue(all(2 <= row.stored_kwh <= 10 for row in steps))
        with self.assertRaisesRegex(ValueError, "consecutive"):
            simulate_electrical(BATTERY, 5, (inputs[0], inputs[2]))
