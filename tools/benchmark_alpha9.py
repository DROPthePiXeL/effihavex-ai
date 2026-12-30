"""Measure real local Alpha.9 performance & bundle metrics (dev host, NOT Intel N100)."""

from __future__ import annotations

from datetime import UTC, datetime
from gzip import compress
import json
from math import pi, sin
from pathlib import Path
import platform
import sys
import tempfile
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "custom_components") not in sys.path:
    sys.path.insert(0, str(ROOT / "custom_components"))

from effihavex_ai.ehx_core.backtest_faults import run_fault_injection_suite  # noqa: E402
from effihavex_ai.ehx_core.building_learning import learn_cross_domain_relationships  # noqa: E402
from effihavex_ai.ehx_core.cashflow import CashFlowSpec, evaluate_cashflow, monte_carlo_npv  # noqa: E402
from effihavex_ai.ehx_core.digital_twin_geometry import extrude_floor_plan_to_3d  # noqa: E402
from effihavex_ai.ehx_core.optimization_coordinator import (  # noqa: E402
    ActionCandidate,
    coordinate_actions,
    generate_pareto_frontier,
)
from effihavex_ai.storage import OperationalStore  # noqa: E402


def _bench(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    fn()
    ms = round((time.perf_counter() - t0) * 1000.0, 3)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"latency_ms": ms, "peak_mem_kib": round(peak / 1024.0, 2)}


def main() -> None:
    panel = ROOT / "custom_components" / "effihavex_ai" / "panel"
    initial_names = ("advisory-panel.js", "tokens.css", "panel.css")
    lazy_3d_names = (
        "digital-twin-hub.js",
        "twin-3d-engine.js",
        "twin-glb-loader.js",
        "twin-geometry-mesh.js",
        "floor-plan-studio.js",
        "room-intelligence.js",
    )
    alpha9_feature_names = (
        "notification-center.js",
        "data-quality-panel.js",
        "decision-inspector.js",
        "backtesting.js",
        "system-versions.js",
        "topology-studio.js",
    )

    def _sizes(names):
        existing = [panel / n for n in names if (panel / n).is_file()]
        raw = sum(p.stat().st_size for p in existing)
        gz = sum(len(compress(p.read_bytes(), mtime=0)) for p in existing)
        return {"files": len(existing), "raw_bytes": raw, "gzip_bytes": gz}

    # Custom 2-floor concave L-shape + trapezoid with doors/windows + gable roof
    plan_2f = {
        "scale_m_per_px": 0.025,
        "orientation_deg": 12,
        "roof_type": "gable",
        "floors": [
            {
                "floor_id": "f0",
                "name": "Ground",
                "elevation_m": 0.0,
                "ceiling_height_m": 2.9,
                "roof_type": "gable",
                "rooms": [
                    {
                        "room_id": "r_salon",
                        "name": "Salon L",
                        "wall_thickness_m": 0.28,
                        "polygon": [[0, 0], [5.5, 0], [5.5, 2.5], [3.0, 2.5], [3.0, 5.0], [0, 5.0]],
                        "doors": [{"wall_index": 0, "offset_m": 1.2, "width_m": 0.9, "height_m": 2.1}],
                        "windows": [{"wall_index": 5, "offset_m": 1.4, "width_m": 1.6, "height_m": 1.4, "sill_height_m": 0.9}],
                    },
                    {
                        "room_id": "r_kitchen",
                        "name": "Kitchen",
                        "wall_thickness_m": 0.24,
                        "polygon": [[5.5, 0], [9.5, 0], [9.0, 3.0], [5.5, 3.0]],
                        "windows": [{"wall_index": 0, "offset_m": 1.0, "width_m": 1.4, "height_m": 1.2, "sill_height_m": 1.0}],
                    },
                ],
                "equipment": [{"id": "hp1", "name": "Heat Pump", "category": "heat_pump_hvac", "x": 1.0, "y": 5.5}],
            },
            {
                "floor_id": "f1",
                "name": "Upper",
                "elevation_m": 3.1,
                "ceiling_height_m": 2.6,
                "roof_type": "gable",
                "rooms": [
                    {
                        "room_id": "r_bed",
                        "name": "Bedroom",
                        "wall_thickness_m": 0.24,
                        "polygon": [[0, 0], [5.0, 0], [5.0, 4.0], [0, 4.0]],
                        "windows": [{"wall_index": 0, "offset_m": 1.2, "width_m": 1.5, "height_m": 1.3, "sill_height_m": 0.9}],
                    },
                ],
                "equipment": [],
            },
        ],
    }

    now = datetime.now(UTC)
    candidates = [
        ActionCandidate(
            f"a{i}",
            f"d{i % 3}",
            f"dev{i}",
            "run",
            expected_cost_delta_pln=-0.15 * (i + 1),
            expected_comfort_score=max(0.2, 0.95 - 0.05 * i),
            expected_efficiency_score=0.75,
        )
        for i in range(10)
    ]
    series_48h = {
        "electricity": [1.0 + 0.6 * sin(2 * pi * i / 24) for i in range(48)],
        "heating": [2.2 - 0.8 * sin(2 * pi * (i - 1) / 24) for i in range(48)],
        "outdoor_temp": [4.0 + 3.0 * sin(2 * pi * (i - 2) / 24) for i in range(48)],
        "dhw": [0.4 + 0.3 * sin(2 * pi * (i + 1) / 12) for i in range(48)],
    }

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "bench_alpha9.sqlite3"

        def _db_bench():
            store = OperationalStore(db_path)
            for i in range(25):
                store.record_building_decision(
                    occurred_at=now, rec_id=f"r{i}", domain="hvac", fingerprint=f"fp{i}", payload={"i": i},
                )
            for j in range(10):
                store.upsert_notification({
                    "notif_id": f"ntf_{j}",
                    "created_at": now.isoformat(),
                    "severity": "warning" if j % 2 == 0 else "info",
                    "category": "system_warning",
                    "title_pl": f"Alert {j}",
                    "title_en": f"Alert {j}",
                    "message_pl": "Test",
                    "message_en": "Test",
                    "read": False,
                    "acknowledged": False,
                    "source_key": f"bench:{j}",
                })
            _ = store.list_notifications(limit=50)
            store.check_integrity()
            store.create_backup(Path(tmp) / "bak_alpha9.sqlite3")

        db_metrics = _bench(_db_bench)
        db_metrics["db_size_bytes"] = db_path.stat().st_size

    report = {
        "schema_version": 1,
        "staging_version": "0.11.0-alpha.9",
        "measured_at": now.isoformat(),
        "host_disclaimer": "Measured on development workstation, NOT target Intel N100 hardware.",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "frontend_bundles": {
            "initial_3_assets": _sizes(initial_names),
            "lazy_3d_and_editor_chunks": _sizes(lazy_3d_names),
            "alpha9_feature_chunks": _sizes(alpha9_feature_names),
            "all_panel_assets": _sizes(sorted(p.name for p in panel.iterdir() if p.suffix in (".js", ".css"))),
        },
        "backend_microbenchmarks": {
            "cashflow_plus_monte_carlo_250": _bench(lambda: (
                evaluate_cashflow(CashFlowSpec(14500.0, 15, 2180.0, 0.05)),
                monte_carlo_npv(CashFlowSpec(14500.0, 15, 2180.0, 0.05), iterations=250, seed=42),
            )),
            "backtest_fault_injection": _bench(run_fault_injection_suite),
            "coordinate_actions_10_plus_pareto": _bench(lambda: (
                coordinate_actions(candidates, now=now),
                generate_pareto_frontier(candidates, now=now),
            )),
            "extrude_2d_to_3d_concave_2f_openings": _bench(lambda: extrude_floor_plan_to_3d(plan_2f)),
            "cross_domain_learning_48h": _bench(lambda: learn_cross_domain_relationships(series_48h)),
            "sqlite_v4_25_decisions_10_notifications_integrity_backup": db_metrics,
        },
    }
    out = ROOT / "docs" / "ALPHA9_PERFORMANCE_BENCHMARK.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
