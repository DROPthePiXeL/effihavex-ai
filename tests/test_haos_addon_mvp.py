"""Tests for the standalone L0 read-only HAOS Add-on MVP foundation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import threading
from urllib.request import Request, urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = ROOT / "effihavex_ai"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

from app.config import AddonConfig  # noqa: E402
from app.data_quality import assess_hourly_series_quality, extract_hourly_deltas  # noqa: E402
from app.mvp_pipeline import run_mvp_cycle  # noqa: E402
from app.source_discovery import (  # noqa: E402
    SourceCandidate,
    detect_duplicate_sources,
    discover_labeled_entities,
    merge_discovered_sources,
    parse_energy_prefs,
)
from app.store import MvpStore  # noqa: E402
from app.supervisor_client import (  # noqa: E402
    DemoHaDataSource,
    ReadOnlyViolationError,
    SupervisorApiError,
    SupervisorHaClient,
    chunk_time_range,
)
from ehx_core.solar import SolarSite, interval_has_daylight  # noqa: E402
from ehx_core.temporal import TimeInterval  # noqa: E402
import run as addon_run  # noqa: E402


# 1. Standalone ehx_core import isolation (no HA Core, no probatio, no custom_components)
def test_standalone_ehx_core_imports_without_ha_or_probatio():
    script = (
        "import sys\n"
        "for mod in ('homeassistant', 'probatio', 'custom_components'):\n"
        "    sys.modules[mod] = None\n"
        "import ehx_core.observer_series\n"
        "import ehx_core.quality_series\n"
        "import ehx_core.solar\n"
        "import ehx_core.forecast_baseline\n"
        "import ehx_core.forecast_weather\n"
        "import ehx_core.tariffs\n"
        "import ehx_core.safe_control\n"
        "import ehx_core.resource_governor\n"
        "print('OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    assert "OK" in proc.stdout


# 2. Supervisor API parser, label discovery, mocked REST/WS & fail-closed L0 guard
class _FakeResp:
    def __init__(self, payload: object) -> None:
        self._data = BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._data.read()

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *_: object) -> None:
        pass


class _FakeWs:
    def __init__(self, handlers: dict[str, object]) -> None:
        self._handlers = handlers
        self._queue: list[dict[str, object]] = [{"type": "auth_required"}]
        self.sent_commands: list[dict[str, object]] = []

    def send_json(self, obj: dict[str, object]) -> None:
        if obj.get("type") == "auth":
            self._queue.append({"type": "auth_ok"})
            return
        self.sent_commands.append(obj)
        cmd = str(obj.get("type"))
        result = self._handlers.get(cmd)
        if callable(result):
            result = result(obj)
        self._queue.append({"id": obj.get("id"), "type": "result", "success": True, "result": result})

    def recv_json(self) -> dict[str, object]:
        return self._queue.pop(0)

    def __enter__(self) -> _FakeWs:
        return self

    def __exit__(self, *_: object) -> None:
        pass


def test_parse_energy_prefs_and_labels():
    prefs = {
        "energy_sources": [
            {
                "type": "grid",
                "flow_from": [{"stat_energy_from": "sensor.grid_in"}],
                "flow_to": [{"stat_energy_to": "sensor.grid_out"}],
            },
            {"type": "solar", "stat_energy_from": "sensor.pv_total"},
            {"type": "battery", "stat_energy_from": "sensor.bat_dis", "stat_energy_to": "sensor.bat_chg"},
        ]
    }
    energy_cands = parse_energy_prefs(prefs)
    assert {(c.role, c.entity_id, c.provenance) for c in energy_cands} == {
        ("import", "sensor.grid_in", "ha_energy_panel"),
        ("export", "sensor.grid_out", "ha_energy_panel"),
        ("pv", "sensor.pv_total", "ha_energy_panel"),
        ("battery_discharge", "sensor.bat_dis", "ha_energy_panel"),
        ("battery_charge", "sensor.bat_chg", "ha_energy_panel"),
    }

    labels = [
        {"label_id": "l1", "name": "EffiHavex import"},
        {"label_id": "l2", "name": "EffiHavex eksport"},
        {"label_id": "l3", "name": "EffiHavex PV"},
    ]
    registry = [
        {"entity_id": "sensor.grid_in", "labels": ["l1"]},  # overlaps Energy Panel
        {"entity_id": "sensor.grid_in_backup", "labels": ["l1"]},
        {"entity_id": "sensor.alt_export", "labels": ["l2"]},
        {"entity_id": "sensor.alt_pv", "labels": ["l3"]},
        {"entity_id": "sensor.unrelated", "labels": ["other"]},
    ]
    label_cands = discover_labeled_entities(labels, registry)
    merged = merge_discovered_sources(energy_cands, label_cands)
    by_pair = {(c.role, c.entity_id): c.provenance for c in merged}
    assert by_pair[("import", "sensor.grid_in")] == "ha_energy_panel"
    assert by_pair[("import", "sensor.grid_in_backup")] == "ha_label"
    assert by_pair[("export", "sensor.alt_export")] == "ha_label"
    assert by_pair[("pv", "sensor.alt_pv")] == "ha_label"
    assert ("import", "sensor.unrelated") not in by_pair


def test_supervisor_client_read_only_lock_and_chunking():
    created_ws: list[_FakeWs] = []

    def ws_factory(_url: str) -> _FakeWs:
        ws = _FakeWs({
            "energy/get_prefs": {"energy_sources": [{"type": "grid", "flow_from": [{"stat_energy_from": "sensor.m1"}]}]},
            "config/label_registry/list": [],
            "config/entity_registry/list": [],
            "recorder/statistics_during_period": lambda msg: {
                "sensor.m1": [{"start": 1_700_000_000_000, "end": 1_700_003_600_000, "sum": 10.5, "state": 10.5}],
            },
        })
        created_ws.append(ws)
        return ws

    client = SupervisorHaClient(
        token="test-token",
        rest_opener=lambda req, timeout=15: _FakeResp({"time_zone": "Europe/Warsaw", "latitude": 52.23, "longitude": 21.01}),
        ws_factory=ws_factory,
    )
    assert client.get_config()["time_zone"] == "Europe/Warsaw"
    assert len(parse_energy_prefs(client.get_energy_prefs())) == 1

    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=30)
    assert len(chunk_time_range(start, end, max_days=14)) == 3
    stats = client.get_hourly_statistics(["sensor.m1"], start, end)
    assert stats["sensor.m1"][0]["start"] == 1_700_000_000.0
    assert len(created_ws[-1].sent_commands) == 3

    # Fail-closed guard: service calls and mutating REST paths MUST raise.
    with pytest.raises(ReadOnlyViolationError):
        client.rest_get("/services/switch/turn_on")
    with pytest.raises(ReadOnlyViolationError):
        client.ws_call("call_service", domain="switch", service="turn_on")

    # Missing SUPERVISOR_TOKEN must fail loudly instead of silently falling back to demo.
    with pytest.raises(SupervisorApiError):
        SupervisorHaClient(token="")


# 3. Duplicate meter detection (0.00% and 0.74% excluded; distinct meter kept)
def test_duplicate_detection_prevents_double_counting():
    base = {h: round(0.5 + (h % 24) * 0.08 + ((h * 3) % 5) * 0.05, 4) for h in range(96)}
    exact_dup = dict(base)
    near_dup = {h: round(v * (1.0074 if h % 2 == 0 else 0.9926), 4) for h, v in base.items()}
    distinct = {h: round(0.2 + ((h * 11) % 7) * 0.35, 4) for h in range(96)}

    cands = [
        SourceCandidate("sensor.main", "import", "ha_energy_panel"),
        SourceCandidate("sensor.dup_exact", "import", "ha_label"),
        SourceCandidate("sensor.dup_074", "import", "ha_label"),
        SourceCandidate("sensor.submeter_heat", "import", "ha_label"),
    ]
    resolved = detect_duplicate_sources(
        cands,
        {
            "sensor.main": base,
            "sensor.dup_exact": exact_dup,
            "sensor.dup_074": near_dup,
            "sensor.submeter_heat": distinct,
        },
        threshold_pct=1.5,
    )
    by_id = {r.entity_id: r for r in resolved}
    assert by_id["sensor.main"].excluded_duplicate is False
    assert by_id["sensor.dup_exact"].excluded_duplicate is True
    assert by_id["sensor.dup_exact"].duplicate_of == "sensor.main"
    assert by_id["sensor.dup_exact"].profile_diff_pct == 0.0
    assert by_id["sensor.dup_074"].excluded_duplicate is True
    assert by_id["sensor.dup_074"].duplicate_of == "sensor.main"
    assert 0.5 <= (by_id["sensor.dup_074"].profile_diff_pct or 0.0) <= 0.9
    assert by_id["sensor.submeter_heat"].excluded_duplicate is False


# 4. PV night-sleep classification vs daytime gap + counter drop detection
def test_pv_night_sleep_vs_daytime_gap_and_counter_drop():
    site = SolarSite(52.23, 21.01)  # Warsaw
    day_start = datetime(2026, 11, 10, 0, 0, tzinfo=UTC)
    starts = [day_start + timedelta(hours=h) for h in range(24)]

    # Build deltas: omit all night hours AND omit 11:00-12:00 UTC midday hour.
    deltas: dict[int, float | None] = {}
    expected_night = 0
    for s in starts:
        ts = int(s.timestamp())
        sun = interval_has_daylight(site, TimeInterval(s, s + timedelta(hours=1)))
        if not sun:
            deltas[ts] = None
            expected_night += 1
        elif s.hour == 11:
            deltas[ts] = None  # genuine daytime telemetry gap
        else:
            deltas[ts] = 1.25

    report = assess_hourly_series_quality(
        "sensor.pv_inv", "pv", starts, deltas, solar_site=site,
    )
    assert expected_night > 0
    assert report.natural_night_sleep_hours == expected_night
    assert report.real_gap_hours == 1
    assert report.cleaned_deltas[int((day_start + timedelta(hours=2)).timestamp())] == 0.0
    assert report.cleaned_deltas[int((day_start + timedelta(hours=11)).timestamp())] is None
    assert report.raw_completeness_pct < report.effective_completeness_pct

    # Cumulative counter drop check (sum decreases 105 -> 90).
    stat_rows = [
        {"start": (day_start - timedelta(hours=1)).timestamp(), "sum": 100.0, "state": 100.0},
        {"start": day_start.timestamp(), "sum": 105.0, "state": 105.0},
        {"start": (day_start + timedelta(hours=1)).timestamp(), "sum": 90.0, "state": 90.0},
        {"start": (day_start + timedelta(hours=2)).timestamp(), "sum": 93.0, "state": 93.0},
    ]
    extracted, _, drops = extract_hourly_deltas(stat_rows, expected_starts=starts[:3])
    assert drops == 1
    assert extracted[int(day_start.timestamp())] == 5.0
    assert extracted[int((day_start + timedelta(hours=1)).timestamp())] is None
    assert extracted[int((day_start + timedelta(hours=2)).timestamp())] == 3.0


# 5. Full MVP pipeline (56 days) + SQLite persistence + cold-start honesty
def test_mvp_pipeline_end_to_end_and_sqlite_roundtrip(tmp_path: Path):
    now = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    cfg = AddonConfig()
    store = MvpStore(tmp_path / "mvp.sqlite3")
    demo = DemoHaDataSource(end_time=now, days=56)

    summary = run_mvp_cycle(demo, cfg, store, now=now, mode="demo")
    assert summary["safety"]["operating_mode"] == "L0_read_only"
    assert summary["safety"]["physical_control_supported"] is False
    assert summary["safety"]["physical_dispatches"] == 0
    assert summary["primary_sources"]["import"] == "sensor.demo_grid_import_kwh"
    assert len(summary["duplicate_pairs"]) == 1
    assert summary["duplicate_pairs"][0]["duplicate_entity"] == "sensor.demo_grid_import_mirror_kwh"

    # PV source should show natural night sleep hours AND the single seeded midday gap.
    pv_src = next(s for s in summary["sources"] if s["role"] == "pv")
    assert pv_src["quality"]["natural_night_sleep_hours"] > 0
    assert pv_src["quality"]["real_gap_hours"] >= 1

    # Tomorrow forecast & monthly bill.
    fc = summary["tomorrow_forecast"]
    assert len(fc["hourly"]) == 24
    assert fc["total_p50_kwh"] is not None and fc["total_p50_kwh"] > 0
    assert fc["total_p10_kwh"] <= fc["total_p50_kwh"] <= fc["total_p90_kwh"]

    bill = summary["monthly_bill"]
    assert bill["currency"] == "PLN"
    assert bill["projected_month_bill"] > 0
    assert bill["month_to_date_kwh"] > 0
    assert bill["remaining_predicted_kwh"] > 0

    # Walk-forward evaluation (hourly, 4h block, daily) with WAPE/MAE/RMSE/Bias.
    ev = summary["accuracy_evaluation"]
    assert ev["status"] == "ready"
    assert ev["zero_future_leakage"] is True
    for h_key in ("hourly", "block_4h", "daily"):
        blk = ev["horizons"][h_key]
        assert blk["local_model"]["wape_pct"] is not None
        assert blk["week_ago_baseline"]["wape_pct"] is not None
        assert blk["local_model"]["mae_kwh"] is not None
        assert blk["local_model"]["rmse_kwh"] is not None
        assert blk["local_model"]["bias_kwh"] is not None

    # SQLite persistence round-trip.
    loaded = store.latest_run()
    assert loaded is not None and loaded["run_id"] == summary["run_id"]
    assert len(store.list_recent_forecasts()) == 1
    assert len(store.list_accuracy_history()) == 6  # 3 horizons x 2 models
    assert len(store.list_source_status()) == 4
    assert store.check_integrity()["integrity_ok"] is True

    # Cold-start honesty: empty HA prefs -> no fabricated forecast or WAPE.
    class _EmptySource:
        is_demo = False
        def get_config(self) -> dict: return {"time_zone": "UTC"}
        def get_energy_prefs(self) -> dict: return {"energy_sources": []}
        def get_label_registry(self) -> list: return []
        def get_entity_registry(self) -> list: return []
        def get_hourly_statistics(self, *_args) -> dict: return {}

    cold = run_mvp_cycle(_EmptySource(), cfg, store, now=now, mode="supervisor")
    assert cold["tomorrow_forecast"]["total_p50_kwh"] is None
    assert cold["monthly_bill"]["projected_month_bill"] is None
    assert cold["accuracy_evaluation"]["status"] == "insufficient_history"


# 6. HAOS Add-on config lock & anti-bloat guard
def test_addon_config_lock_and_no_old_vision_bloat():
    assert (ROOT / "repository.yaml").is_file()
    cfg_text = (ADDON_DIR / "config.yaml").read_text(encoding="utf-8")
    for token in ("ingress: true", "homeassistant_api: true", "hassio_api: true", "L0_read_only", "amd64", "aarch64"):
        assert token in cfg_text

    with pytest.raises(ValueError, match="L0_read_only"):
        AddonConfig(operating_mode="L3_auto")
    with pytest.raises(ValueError, match="compute_threads"):
        AddonConfig(compute_threads=4)

    forbidden_names = {
        "twin-3d-engine.js",
        "twin-glb-loader.js",
        "floor-plan-studio.js",
        "digital-twin-hub.js",
        "block_studio.py",
        "advisory-panel.js",
    }
    addon_files = {p.name for p in ADDON_DIR.rglob("*") if p.is_file()}
    assert forbidden_names.isdisjoint(addon_files)
    # Zero raw hex colors in style.css (tokens live strictly in tokens.css).
    assert "#" not in (ADDON_DIR / "ui" / "style.css").read_text(encoding="utf-8")


# 7. Live in-process Ingress HTTP server smoke test
def test_ingress_http_server_smoke(tmp_path: Path):
    cfg = AddonConfig()
    store = MvpStore(tmp_path / "http_mvp.sqlite3")
    demo = DemoHaDataSource(end_time=datetime(2026, 11, 20, 0, 0, tzinfo=UTC), days=56)
    state = addon_run.AddonState(mode="demo", config=cfg, store=store, source=demo)
    server = addon_run.create_server(state, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        html_body = urlopen(f"{base}/", timeout=5).read().decode("utf-8")
        assert "L0 — tylko odczyt (brak sterowania)" in html_body
        assert "./assets/app.js" in html_body
        assert "http://" not in html_body and "https://" not in html_body

        health = json.loads(urlopen(f"{base}/api/health", timeout=5).read().decode("utf-8"))
        assert health["status"] == "ok" and health["physical_control_supported"] is False

        summary = json.loads(urlopen(f"{base}/api/mvp/summary", timeout=5).read().decode("utf-8"))
        assert summary["tomorrow_forecast"]["total_p50_kwh"] > 0

        req = Request(f"{base}/api/mvp/refresh", method="POST")
        refreshed = json.loads(urlopen(req, timeout=5).read().decode("utf-8"))
        assert refreshed["run_id"] >= summary["run_id"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
