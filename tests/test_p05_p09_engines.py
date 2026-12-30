"""P05–P09 Engine Tests (stdlib unittest — runs on Windows .venv & Linux WSL2).

Includes the authoritative REQ-FIN-01 cash-flow validation fixture:
    CapEx EUR 14,500 | Savings EUR 2,180/yr | 15 yr | 5% discount rate
    Expected approx.: Simple ~6.65 yr, Discounted ~8.3 yr, NPV ~EUR 8,128, IRR ~12.4%
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "custom_components") not in sys.path:
    sys.path.insert(0, str(ROOT / "custom_components"))

from effihavex_ai.ehx_core.backtest_faults import run_fault_injection_suite, run_rolling_origin_backtest  # noqa: E402
from effihavex_ai.ehx_core.canonical_model import ExecutionContext  # noqa: E402
from effihavex_ai.ehx_core.cashflow import (  # noqa: E402
    CashFlowSpec,
    evaluate_cashflow,
    guard_annualization,
    monte_carlo_npv,
)
from effihavex_ai.ehx_core.digital_twin_geometry import validate_gltf_glb_asset  # noqa: E402
from effihavex_ai.ehx_core.multi_resource_engines import (  # noqa: E402
    analyze_building_envelope,
    analyze_fuel_system,
    analyze_hvac_thermal,
    analyze_water_network,
    circadian_lighting_target,
    compare_tariff_contracts,
    eval_safe_tariff_formula,
    plan_ev_charging,
    register_custom_resource_domain,
)
from effihavex_ai.ehx_core.relationship_graph import LinkKind, RelationshipEdge, build_relationship_graph  # noqa: E402
from effihavex_ai.ehx_core.safe_control import SafeControlGateway  # noqa: E402
from effihavex_ai.ehx_core.visual_automation import simulate_automation_flow, validate_automation_flow  # noqa: E402


class TestP05P09Engines(unittest.TestCase):
    def test_cashflow_reference_fixture_and_edge_cases(self) -> None:
        # Authoritative fixture: EUR 14,500 / EUR 2,180/yr / 15 yr / 5%
        spec = CashFlowSpec(initial_capex=14500.0, horizon_years=15, annual_gross_savings=2180.0, discount_rate=0.05, currency="EUR")
        res = evaluate_cashflow(spec)
        self.assertAlmostEqual(res["simple_payback_years"], 6.65, delta=0.02)
        self.assertAlmostEqual(res["discounted_payback_years"], 8.29, delta=0.1)
        self.assertAlmostEqual(res["npv_unrounded"], 8127.654523, delta=0.000001)
        self.assertAlmostEqual(res["irr_unrounded"] * 100, 12.44706435, delta=0.00000001)
        self.assertEqual(res["irr_pct"], 12.45)
        self.assertEqual((res["simple_payback_whole_year"], res["discounted_payback_whole_year"]), (7, 9))
        self.assertEqual(res["irr_status"], "unique")
        self.assertEqual(res["payback_status"], "achieved")

        mc = monte_carlo_npv(spec, iterations=120, seed=42)
        self.assertEqual(mc["provenance"], "simulated")
        self.assertLessEqual(mc["p10_npv"], mc["p90_npv"])

        # Undefined IRR (no sign change)
        no_sc = evaluate_cashflow(CashFlowSpec(0, 3, 0, custom_cashflows=(100, 100, 100)))
        self.assertIsNone(no_sc["irr"])
        self.assertEqual(no_sc["irr_status"], "undefined_no_sign_change")

        # Multiple sign changes
        multi = evaluate_cashflow(CashFlowSpec(0, 3, 0, custom_cashflows=(-100, 230, -132)))
        self.assertEqual(multi["irr_status"], "multiple_sign_changes")

        # Negative NPV & non-payback
        neg = evaluate_cashflow(CashFlowSpec(initial_capex=20000, horizon_years=5, annual_gross_savings=1000, discount_rate=0.05))
        self.assertLess(neg["npv"], 0)
        self.assertEqual(neg["payback_status"], "not_achieved")

        # Short winter window annualization guard
        self.assertFalse(guard_annualization(30, has_seasonal_model=False)["annualization_allowed"])
        self.assertTrue(guard_annualization(30, has_seasonal_model=True)["annualization_allowed"])

    def test_multi_resource_engines(self) -> None:
        hvac = analyze_hvac_thermal(mass_flow_kg_s=0.2, supply_temp_c=40.0, return_temp_c=35.0, electrical_input_kw=1.1, outdoor_temp_c=2.0)
        self.assertTrue(hvac["separated_thermal_vs_electrical"])
        self.assertEqual(hvac["thermal_output_kw"], "4.1860")

        water = analyze_water_network(mains_in_l=100.0, hot_water_l=40.0, cold_water_l=60.0)
        self.assertTrue(water["balance"]["balanced"])
        self.assertTrue(water["potable_isolated_from_heating"])

        fuel = analyze_fuel_system(fuel_type="lpg", consumed_units=10, unit="L", calorific_kwh_per_unit=7.0, price_per_kwh=0.12, currency="EUR", tank_level_units=700, daily_avg_units=10)
        self.assertEqual(fuel["energy_kwh"], 70.0)
        self.assertEqual(fuel["days_remaining_estimate"], 70.0)

        ev = plan_ev_charging(battery_kwh=60, current_soc_pct=50, target_soc_pct=80, max_charger_kw=11, grid_fuse_limit_kw=17.3, household_load_kw=2.3, hours_until_departure=5, v2g_requested=True, v2g_hardware_qualified=False)
        self.assertTrue(ev["achievable_before_departure"])
        self.assertFalse(ev["v2g_allowed"])
        self.assertEqual(ev["v2g_lock_reason"], "hardware_not_qualified")

        env = analyze_building_envelope([{"name": "Wall", "u_value_w_m2k": 0.2, "area_m2": 100}], volume_m3=300, infiltration_ach=0.4, delta_t_k=20)
        self.assertGreater(env["net_heating_demand_kw"], 0)
        self.assertEqual(circadian_lighting_target(12, occupied=True, daylight_lux=600)["target_brightness_pct"], 0)
        self.assertAlmostEqual(eval_safe_tariff_formula("base * (1 + tax)", {"base": 0.2, "tax": 0.19}), 0.238, places=4)
        ranked = compare_tariff_contracts(hourly_import_kwh=[10, 10], hourly_export_kwh=[5, 0], contracts=[
            {"contract_id": "a", "currency": "EUR", "import_rate": 0.30, "export_rate": 0.10},
            {"contract_id": "b", "currency": "EUR", "import_rate": 0.20, "export_rate": 0.08},
        ])
        self.assertEqual(ranked[0]["contract_id"], "b")
        self.assertTrue(register_custom_resource_domain("biomass", "Wood Pellets", "kg", currency="EUR")["custom"])

    def test_digital_twin_glb_and_gltf_validation(self) -> None:
        valid_glb = struct.pack("<4sII", b"glTF", 2, 12)
        self.assertTrue(validate_gltf_glb_asset(valid_glb, fmt="glb")["valid"])
        self.assertFalse(validate_gltf_glb_asset(b"not-a-glb", fmt="glb")["valid"])
        bad_gltf = b'{"asset":{"version":"2.0"},"buffers":[{"uri":"https://evil.example/x.bin"}]}'
        self.assertFalse(validate_gltf_glb_asset(bad_gltf, fmt="gltf")["valid"])

    def test_relationship_graph_causal_separation(self) -> None:
        graph = build_relationship_graph(
            [{"id": "a"}, {"id": "b"}],
            [
                RelationshipEdge("e1", "a", "b", LinkKind.STATISTICAL_CORRELATION, "corr", correlation_r=0.8),
                RelationshipEdge("e2", "a", "b", LinkKind.VALIDATED_CAUSAL, "heat"),
            ],
        )
        self.assertEqual(graph["summary"]["validated_causal_count"], 1)
        self.assertEqual(graph["summary"]["correlation_only_count"], 1)
        self.assertIn("Correlation does not imply causation", graph["invariant_notice"])

    def test_visual_automation_write_locked(self) -> None:
        flow = {
            "nodes": [
                {"id": "t1", "kind": "trigger"},
                {"id": "a1", "kind": "action", "device_id": "hp_1", "action": "set_temp", "target_value": 21.0},
            ],
            "edges": [{"source": "t1", "target": "a1"}],
        }
        v = validate_automation_flow(flow)
        self.assertTrue(v["valid"])
        self.assertIn("action_without_explicit_safety_guard_node", v["warnings"])
        sim = simulate_automation_flow(flow, gateway=SafeControlGateway(), context=ExecutionContext.SIMULATION, now=datetime.now(UTC))
        self.assertFalse(sim["physical_execution_allowed"])
        self.assertIn("write_lock_non_live_context", sim["trace"][1]["gateway_result"]["rejection_reasons"])

    def test_backtest_no_leakage_and_fault_injection(self) -> None:
        with self.assertRaises(ValueError):
            run_rolling_origin_backtest([1, 2, 3], [1, 2, 3], train_end_index=3, test_start_index=1)
        bt = run_rolling_origin_backtest([10, 11, 12, 13, 14], [10.1, 11.2, 11.8, 13.1, 14.3], train_end_index=2, test_start_index=2)
        self.assertTrue(bt["no_future_leakage"])
        self.assertEqual(bt["sample_count"], 3)
        fi = run_fault_injection_suite()
        self.assertEqual(fi["passed_count"], 5)


if __name__ == "__main__":
    unittest.main()
