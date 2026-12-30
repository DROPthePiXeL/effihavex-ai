"""Measure real local Alpha.8 performance & bundle metrics (dev host, NOT Intel N100)."""

from __future__ import annotations

from datetime import UTC, datetime
from gzip import compress
import json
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
from effihavex_ai.ehx_core.cashflow import CashFlowSpec, evaluate_cashflow, monte_carlo_npv  # noqa: E402
from effihavex_ai.ehx_core.digital_twin_geometry import extrude_floor_plan_to_3d  # noqa: E402
from effihavex_ai.ehx_core.optimization_coordinator import ActionCandidate, coordinate_actions  # noqa: E402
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
    lazy_3d_names = ("digital-twin-hub.js", "twin-3d-engine.js", "floor-plan-studio.js", "room-intelligence.js")

    def _sizes(names):
        raw = sum((panel / n).stat().st_size for n in names if (panel / n).is_file())
        gz = sum(len(compress((panel / n).read_bytes(), mtime=0)) for n in names if (panel / n).is_file())
        return {"files": len(names), "raw_bytes": raw, "gzip_bytes": gz}

    plan = {
        "scale_m_per_px": 0.02,
        "orientation_deg": 0,
        "floors": [{
            "floor_id": "f0", "elevation_m": 0.0, "ceiling_height_m": 2.7,
            "rooms": [{"room_id": f"r{i}", "name": f"Room {i}", "polygon": [[i * 4, 0], [i * 4 + 4, 0], [i * 4 + 4, 4], [i * 4, 4]]} for i in range(6)],
            "equipment": [{"id": "hp", "name": "HP", "category": "heat_pump_hvac", "x": 1, "y": 5}],
        }],
    }
    now = datetime.now(UTC)

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "bench.sqlite3"
        def _db_bench():
            store = OperationalStore(db_path)
            for i in range(25):
                store.record_building_decision(occurred_at=now, rec_id=f"r{i}", domain="hvac", fingerprint=f"fp{i}", payload={"i": i})
            store.check_integrity()
            store.create_backup(Path(tmp) / "bak.sqlite3")
        db_metrics = _bench(_db_bench)
        db_metrics["db_size_bytes"] = db_path.stat().st_size

    report = {
        "schema_version": 1,
        "measured_at": now.isoformat(),
        "host_disclaimer": "Measured on development workstation, NOT target Intel N100 hardware.",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "frontend_bundles": {
            "initial_3_assets": _sizes(initial_names),
            "lazy_3d_and_editor_chunks": _sizes(lazy_3d_names),
            "all_panel_assets": _sizes(sorted(p.name for p in panel.iterdir() if p.suffix in (".js", ".css"))),
        },
        "backend_microbenchmarks": {
            "cashflow_plus_monte_carlo_250": _bench(lambda: (
                evaluate_cashflow(CashFlowSpec(14500.0, 15, 2180.0, 0.05)),
                monte_carlo_npv(CashFlowSpec(14500.0, 15, 2180.0, 0.05), iterations=250, seed=42),
            )),
            "backtest_fault_injection": _bench(run_fault_injection_suite),
            "coordinate_actions_10": _bench(lambda: coordinate_actions(
                [ActionCandidate(f"a{i}", f"d{i}", f"dev{i}", "run", expected_cost_delta_pln=-0.2) for i in range(10)],
                now=now,
            )),
            "extrude_2d_to_3d_6_rooms": _bench(lambda: extrude_floor_plan_to_3d(plan)),
            "sqlite_v4_25_writes_integrity_backup": db_metrics,
        },
    }
    out = ROOT / "docs" / "ALPHA8_PERFORMANCE_BENCHMARK.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
