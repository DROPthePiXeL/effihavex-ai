"""Tests for the standalone L0 read-only HAOS Add-on MVP foundation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from http.client import HTTPResponse
from urllib.request import Request

import pytest

ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = ROOT / "effihavex_ai"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

sys.path.insert(0, str(ADDON_DIR / "vendor"))

from app.config import AddonConfig  # noqa: E402
from app.data_quality import assess_hourly_series_quality, extract_hourly_deltas  # noqa: E402
from app.mvp_pipeline import (  # noqa: E402
    _build_hour_starts,
    _evaluate_walk_forward,
    run_mvp_cycle,
)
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
        cwd=ADDON_DIR / "vendor",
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


# 4. PV night-sleep classification vs daytime gap + morning sum carryover + counter drop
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

    # Morning PV sum carryover: omit night rows between sunset (14:00 UTC) and sunrise (06:00 UTC next day).
    carry_start = datetime(2026, 11, 10, 14, 0, tzinfo=UTC)
    carry_expected = [carry_start + timedelta(hours=h) for h in range(18)]  # 14:00 -> 07:00 next day
    carry_rows = [{"start": (carry_start - timedelta(hours=1)).timestamp(), "sum": 50.0, "state": 50.0}]
    cum = 50.0
    for s in carry_expected:
        if interval_has_daylight(site, TimeInterval(s, s + timedelta(hours=1))):
            cum += 1.5
            carry_rows.append({"start": s.timestamp(), "sum": cum, "state": cum})
    c_deltas, c_sums, c_drops = extract_hourly_deltas(
        carry_rows, expected_starts=carry_expected, role="pv", solar_site=site,
    )
    c_rep = assess_hourly_series_quality(
        "sensor.pv_inv", "pv", carry_expected, c_deltas,
        counter_drop_count=c_drops, solar_site=site, observed_sums=c_sums,
    )
    assert c_drops == 0
    assert c_rep.real_gap_hours == 0
    assert c_rep.natural_night_sleep_hours > 0
    # First sunrise hour gets exact carried-over delta (1.5 kWh), not None/gap.
    sunrise_slot = next(
        s for s in carry_expected
        if s.date() > carry_start.date() and interval_has_daylight(site, TimeInterval(s, s + timedelta(hours=1)))
    )
    assert c_deltas[int(sunrise_slot.timestamp())] == pytest.approx(1.5)

    # Counter drop across night sleep must STILL be detected as a drop.
    drop_rows = [
        {"start": (carry_start - timedelta(hours=1)).timestamp(), "sum": 50.0, "state": 50.0},
        {"start": carry_start.timestamp(), "sum": 52.0, "state": 52.0},
        {"start": sunrise_slot.timestamp(), "sum": 40.0, "state": 40.0},  # drop across night!
    ]
    d_deltas, d_sums, d_drops = extract_hourly_deltas(
        drop_rows, expected_starts=carry_expected, role="pv", solar_site=site,
    )
    assert d_drops == 1
    assert d_deltas[int(sunrise_slot.timestamp())] is None
    assert d_sums[int(sunrise_slot.timestamp())] is None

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
    cfg = AddonConfig(tariff_confirmed=True, tariff_currency="PLN", flat_import_rate=1.15,
                      flat_export_rate=.35, monthly_fixed_charge=0)
    store = MvpStore(tmp_path / "mvp.sqlite3")
    demo = DemoHaDataSource(end_time=now, days=56)

    summary = run_mvp_cycle(demo, cfg, store, now=now, mode="demo")
    assert summary["safety"]["operating_mode"] == "L0_read_only"
    assert summary["safety"]["physical_control_supported"] is False
    assert summary["safety"]["physical_dispatches"] == 0
    assert summary["primary_sources"]["import"] == "sensor.demo_grid_import_kwh"
    assert len(summary["duplicate_pairs"]) == 1
    assert summary["duplicate_pairs"][0]["duplicate_entity"] == "sensor.demo_grid_import_mirror_kwh"

    # PV source should show natural night sleep hours and EXACTLY 1 real daytime gap (zero false sunrise gaps).
    pv_src = next(s for s in summary["sources"] if s["role"] == "pv")
    assert pv_src["quality"]["natural_night_sleep_hours"] > 0
    assert pv_src["quality"]["real_gap_hours"] == 1

    # Tomorrow forecast & monthly bill (with variable vs fixed breakdown).
    fc = summary["tomorrow_forecast"]
    assert len(fc["hourly"]) == 24
    assert fc["total_p50_kwh"] is not None and fc["total_p50_kwh"] > 0
    assert fc["total_p10_kwh"] is None and fc["total_p90_kwh"] is None
    assert all(r["p10_kwh"] <= r["p50_kwh"] <= r["p90_kwh"] for r in fc["hourly"])

    bill = summary["monthly_bill"]
    assert bill["currency"] == "PLN"
    assert bill["projected_month_bill"] > 0
    assert bill["month_to_date_kwh"] > 0
    assert bill["remaining_predicted_kwh"] > 0
    assert bill["variable_cost"] is not None
    assert bill["fixed_charge"] == 0.0

    # Walk-forward evaluation (hourly, 4h block, daily) with WAPE/MAE/RMSE/Bias/MBE/Bias% for BOTH models.
    ev = summary["accuracy_evaluation"]
    assert ev["status"] == "ready"
    assert ev["zero_future_leakage"] is True
    for h_key in ("hourly", "block_4h", "daily"):
        blk = ev["horizons"][h_key]
        for model_key in ("local_model", "week_ago_baseline"):
            assert blk[model_key]["wape_pct"] is not None
            assert blk[model_key]["mae_kwh"] is not None
            assert blk[model_key]["rmse_kwh"] is not None
            assert blk[model_key]["bias_kwh"] is not None
            assert blk[model_key]["mbe_kwh"] == blk[model_key]["bias_kwh"]
            assert blk[model_key]["bias_pct"] is not None

    # SQLite persistence round-trip.
    loaded = store.latest_run()
    assert loaded is not None and loaded["run_id"] == summary["run_id"]
    assert len(store.list_recent_forecasts()) == 1
    acc_rows = store.list_accuracy_history()
    assert len(acc_rows) == 6  # 3 horizons x 2 models
    assert all(r["bias_pct"] is not None and "mbe_kwh" in r for r in acc_rows)
    assert len(store.list_source_status()) == 4
    assert store.check_integrity()["integrity_ok"] is True
    assert store.check_integrity()["schema_version"] == 4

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


# 7. In-memory Ingress HTTP server smoke test (incl. /api/settings & /api/history)
def test_ingress_http_server_smoke(tmp_path: Path):

    db_path = tmp_path / "http_mvp.sqlite3"
    cfg = AddonConfig()
    store = MvpStore(db_path)
    demo = DemoHaDataSource(end_time=datetime(2026, 11, 20, 0, 0, tzinfo=UTC), days=56)
    state = addon_run.AddonState(mode="demo", config=cfg, store=store, source=demo)
    def urlopen(target, timeout=5):
        # Feed actual HTTP bytes to the handler without binding a socket.
        req = Request(target) if isinstance(target, str) else target
        data = req.data or b""
        raw = (f"{req.get_method()} {req.selector} HTTP/1.1\r\nConnection: close\r\n"
               f"Content-Length: {len(data)}\r\n\r\n").encode() + data
        class MemorySocket:
            def __init__(self, payload):
                self.incoming, self.outgoing = BytesIO(payload), BytesIO()
            def makefile(self, *args):
                return self.incoming
            def sendall(self, value):
                self.outgoing.write(value)
        stream = MemorySocket(raw)
        addon_run.make_handler(state)(stream, ("offline", 0), None)
        response = HTTPResponse(MemorySocket(stream.outgoing.getvalue()))
        response.begin()
        return response

    base = "http://offline.invalid"
    html_body = urlopen(f"{base}/", timeout=5).read().decode("utf-8")
    assert "L0 — tylko odczyt (brak sterowania)" in html_body
    assert "./assets/app.js" in html_body
    assert "http://" not in html_body and "https://" not in html_body

    # Every module imported by the Ingress shell must be on the asset allowlist.
    for asset in ("/assets/advanced_rates.js", "/assets/advanced_rates.css",
                  "/assets/learning.js", "/assets/learning.css", "/assets/media.js", "/assets/media.css",
                  "/assets/resources.js", "/assets/resources.css", "/assets/rates.js", "/assets/rates.css", "/assets/outlook.js", "/assets/outlook.css",
                  "/assets/insights.js", "/assets/insights.css", "/assets/dashboard.js", "/assets/home.js", "/assets/planner.js",
                  "/assets/dashboard.css", "/assets/home.css", "/assets/i18n.js", "/assets/locales/pl.json", "/assets/locales/en.json"):
        assert urlopen(f"{base}{asset}", timeout=5).status == 200

    health = json.loads(urlopen(f"{base}/api/health", timeout=5).read().decode("utf-8"))
    assert health["status"] == "ok" and health["physical_control_supported"] is False

    # Settings default from config, then persist strictly whitelisted language change.
    settings_init = json.loads(urlopen(f"{base}/api/settings", timeout=5).read().decode("utf-8"))
    assert settings_init["language"] == "pl"
    assert settings_init["language_source"] == "addon_config"
    assert settings_init["addon_config"]["tariff_plan"] == "flat"

    def _post_settings(payload: dict) -> int:
        req_s = Request(
            f"{base}/api/settings",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req_s) as resp:
            return resp.status

    assert _post_settings({"language": "de"}) == 400
    assert _post_settings({"autonomy_level": "L2"}) == 400
    assert _post_settings({"language": "en", "extra": True}) == 400

    req_ok = Request(
        f"{base}/api/settings",
        data=json.dumps({"language": "en"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    updated = json.loads(urlopen(req_ok, timeout=5).read().decode("utf-8"))
    assert updated["language"] == "en"
    assert updated["language_source"] == "user_override"

    # Verify persistence across fresh MvpStore instance.
    assert MvpStore(db_path).get_setting("language") == "en"

    summary = json.loads(urlopen(f"{base}/api/mvp/summary", timeout=5).read().decode("utf-8"))
    assert summary["tomorrow_forecast"]["total_p50_kwh"] > 0
    assert summary["addon_version"] == settings_init["addon_version"] == "0.5.0-mvp.1"
    assert set(summary["energy"]["periods"]) == {"hour", "today", "yesterday", "week", "month"}
    assert summary["energy"]["sources"]["import"] == summary["primary_sources"]["import"]
    assert summary["home_candidates"] and not summary["home"]["configured"]
    cached = addon_run.stale_snapshot(summary, "restart")
    assert cached["energy"]["states"]["import"] == "stale"
    assert summary["energy"]["states"]["import"] == "fresh"
    assert summary["autonomy"]["current_level"] == "L0"
    assert summary["autonomy"]["control_enabled"] is False
    assert summary["autonomy"]["sent_commands_count"] == 0

    req = Request(f"{base}/api/mvp/refresh", method="POST")
    refreshed = json.loads(urlopen(req, timeout=5).read().decode("utf-8"))
    assert refreshed["run_id"] >= summary["run_id"]

    hist = json.loads(urlopen(f"{base}/api/history", timeout=5).read().decode("utf-8"))
    assert len(hist["history"]) >= 2
    assert hist["history"][0]["run_id"] < hist["history"][-1]["run_id"]


# 8. Causal drift correction (-15% step shift => |Bias %| < 5%) & i-168 lag fallback
def test_causal_bias_correction_and_i168_fallback():
    from zoneinfo import ZoneInfo

    now = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)
    starts = _build_hour_starts(now - timedelta(days=56), now)
    zone = ZoneInfo("Europe/Warsaw")

    deltas: dict[int, float | None] = {}
    for i, s in enumerate(starts):
        loc = s.astimezone(zone)
        base = 0.6 + (0.5 if 17 <= loc.hour <= 21 else 0.0) + (0.2 if loc.weekday() >= 5 else 0.0)
        if i >= 42 * 24:
            base *= 0.85  # synthetic -15% drop
        deltas[int(s.timestamp())] = round(base, 4)

    ev = _evaluate_walk_forward(starts, deltas, zone, median_weight=0.625)
    assert ev["status"] == "ready"
    assert ev["zero_future_leakage"] is True
    assert ev["bias_correction_enabled"] is True
    assert abs(ev["horizons"]["daily"]["local_model"]["bias_pct"]) < 5.0
    assert ev["horizons"]["daily"]["week_ago_baseline"]["bias_pct"] is not None
    assert ev["horizons"]["daily"]["week_ago_baseline"]["mbe_kwh"] is not None
    assert ev["confidence"] == "normal"

    # Remove a 24h block 7 days before the penultimate day to force i-168 fallback.
    deltas_gap = dict(deltas)
    for s in starts[48 * 24 : 49 * 24]:
        deltas_gap[int(s.timestamp())] = None
    ev_gap = _evaluate_walk_forward(starts, deltas_gap, zone, median_weight=0.625)
    assert ev_gap["status"] == "ready"
    assert ev_gap["i168_fallback_used_hours"] >= 24
    assert ev_gap["confidence"] == "reduced_due_to_i168_fallback"
    # Total evaluated hours should only drop by the 24 missing actuals, NOT an extra 24 for missing i-168.
    assert ev_gap["evaluated_hours"] == ev["evaluated_hours"] - 24


# 9. SQLite v1 -> v4 & v2 -> v4 additive migrations (preserves existing rows)
def test_sqlite_v1_and_v2_to_v4_migration(tmp_path: Path):
    import sqlite3

    # v1 -> v3
    db_v1 = tmp_path / "legacy_v1.sqlite3"
    conn = sqlite3.connect(db_v1)
    conn.executescript(
        """
        CREATE TABLE mvp_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            generated_at TEXT NOT NULL, mode TEXT NOT NULL, operating_mode TEXT NOT NULL,
            time_zone TEXT NOT NULL, primary_import_entity TEXT, tomorrow_kwh_p50 REAL,
            projected_month_bill REAL, currency TEXT, model_wape_hourly_pct REAL,
            baseline_wape_hourly_pct REAL, payload_json TEXT NOT NULL
        ) STRICT;
        CREATE TABLE accuracy_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL, evaluated_at TEXT NOT NULL, granularity TEXT NOT NULL,
            model_name TEXT NOT NULL, sample_count INTEGER NOT NULL,
            wape_pct REAL, mae_kwh REAL, rmse_kwh REAL, bias_kwh REAL
        ) STRICT;
        INSERT INTO mvp_runs (generated_at, mode, operating_mode, time_zone, payload_json)
        VALUES ('2026-11-01T00:00:00+00:00', 'demo', 'L0_read_only', 'Europe/Warsaw', '{"addon_version":"0.1.0-mvp.1"}');
        PRAGMA user_version = 1;
        """
    )
    conn.close()

    store_v1 = MvpStore(db_v1)
    assert store_v1.check_integrity() == {"schema_version": 4, "integrity_ok": True, "detail": "ok"}
    assert store_v1.latest_run() is not None
    assert store_v1.latest_run()["addon_version"] == "0.1.0-mvp.1"
    store_v1.set_setting("language", "en")
    assert store_v1.get_setting("language") == "en"
    conn2 = sqlite3.connect(db_v1)
    cols = {row[1] for row in conn2.execute("PRAGMA table_info(accuracy_metrics)").fetchall()}
    tables = {row[0] for row in conn2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn2.close()
    assert "bias_pct" in cols
    assert "app_settings" in tables

    # v2 -> v3
    db_v2 = tmp_path / "legacy_v2.sqlite3"
    conn_v2 = sqlite3.connect(db_v2)
    conn_v2.executescript(
        """
        CREATE TABLE mvp_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            generated_at TEXT NOT NULL, mode TEXT NOT NULL, operating_mode TEXT NOT NULL,
            time_zone TEXT NOT NULL, primary_import_entity TEXT, tomorrow_kwh_p50 REAL,
            projected_month_bill REAL, currency TEXT, model_wape_hourly_pct REAL,
            baseline_wape_hourly_pct REAL, payload_json TEXT NOT NULL
        ) STRICT;
        CREATE TABLE accuracy_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL, evaluated_at TEXT NOT NULL, granularity TEXT NOT NULL,
            model_name TEXT NOT NULL, sample_count INTEGER NOT NULL,
            wape_pct REAL, mae_kwh REAL, rmse_kwh REAL, bias_kwh REAL, bias_pct REAL
        ) STRICT;
        INSERT INTO mvp_runs (generated_at, mode, operating_mode, time_zone, payload_json)
        VALUES ('2026-11-15T00:00:00+00:00', 'supervisor', 'L0_read_only', 'Europe/Warsaw', '{"addon_version":"0.1.0-mvp.2"}');
        PRAGMA user_version = 2;
        """
    )
    conn_v2.close()

    store_v2 = MvpStore(db_v2)
    assert store_v2.check_integrity() == {"schema_version": 4, "integrity_ok": True, "detail": "ok"}
    assert store_v2.latest_run() is not None
    assert store_v2.latest_run()["addon_version"] == "0.1.0-mvp.2"
    assert store_v2.get_setting("language") is None
    store_v2.set_setting("language", "pl")
    assert MvpStore(db_v2).get_setting("language") == "pl"


# 10. Vendor sync parity, standalone Docker context, GHCR workflow & UI Polish checks
def test_vendor_sync_dockerfile_workflow_and_ui_polish():
    proc = subprocess.run(
        [sys.executable, "-B", "tools/sync_addon_core.py", "--check"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}"

    dockerfile = (ADDON_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert "vendor/ehx_core/" in dockerfile
    assert "custom_components/" not in dockerfile
    # Must NOT drop to a non-root USER (HAOS Supervisor mounts /data/options.json as root:root 0600).
    for line in dockerfile.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        assert not stripped.upper().startswith("USER "), f"Unexpected USER directive in Dockerfile: {stripped}"

    # Verify config.yaml version bump and that all required schema keys have non-null defaults in options.
    cfg_lines = (ADDON_DIR / "config.yaml").read_text(encoding="utf-8").splitlines()
    assert any(line.strip() == 'version: "0.5.0-mvp.1"' for line in cfg_lines)

    def _parse_section(section_name: str) -> dict[str, str]:
        result: dict[str, str] = {}
        in_section = False
        for line in cfg_lines:
            if line.strip() == f"{section_name}:" and not line.startswith(" "):
                in_section = True
                continue
            if in_section:
                if line and not line.startswith(" "):
                    break
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or ":" not in stripped:
                    continue
                k, v = stripped.split(":", 1)
                result[k.strip()] = v.strip()
        return result

    options = _parse_section("options")
    schema = _parse_section("schema")
    assert {"latitude_deg", "longitude_deg", "tariff_currency", "flat_import_rate"}.isdisjoint(options)
    for key, spec in schema.items():
        if spec.endswith("?"):
            continue
        assert key in options, f"Missing required default option '{key}' in config.yaml"
        assert options[key].lower() not in ("", "null", "none", "~"), f"Null default for required option '{key}'"

    # Confirm parsed options validate cleanly with AddonConfig.
    parsed_opts: dict[str, object] = {}
    for k, raw_v in options.items():
        unquoted = raw_v.strip('"').strip("'")
        if raw_v.startswith(('"', "'")):
            parsed_opts[k] = unquoted
        elif unquoted.lower() in ("null", "none", "~"):
            parsed_opts[k] = None
        else:
            try:
                parsed_opts[k] = int(unquoted) if "." not in unquoted else float(unquoted)
            except ValueError:
                parsed_opts[k] = unquoted
    cfg_obj = AddonConfig.from_options_dict(parsed_opts)
    assert cfg_obj.operating_mode == "L0_read_only"
    assert cfg_obj.latitude_deg is cfg_obj.longitude_deg is None
    assert not cfg_obj.tariff_confirmed

    wf_path = ROOT / ".github" / "workflows" / "addon-image.yml"
    assert wf_path.is_file()
    wf_text = wf_path.read_text(encoding="utf-8")
    for token in ("linux/amd64,linux/aarch64", "context: effihavex_ai", "sync_addon_core.py --check", "ghcr.io"):
        assert token in wf_text

    html_txt = (ADDON_DIR / "ui" / "index.html").read_text(encoding="utf-8")
    js_txt = (ADDON_DIR / "ui" / "app.js").read_text(encoding="utf-8")
    i18n_txt = (ADDON_DIR / "ui" / "i18n.js").read_text(encoding="utf-8")
    pl_dict = json.loads((ADDON_DIR / "ui" / "locales" / "pl.json").read_text(encoding="utf-8"))
    en_dict = json.loads((ADDON_DIR / "ui" / "locales" / "en.json").read_text(encoding="utf-8"))
    assert "Bias (%)" in html_txt
    assert "bill-bias-warning" in html_txt
    assert "observer_series" not in html_txt
    for view_id in ("overview", "home", "media", "insights", "costs", "forecasts", "sources", "autonomy", "settings"):
        assert f'id="view-{view_id}"' in html_txt
    assert "WAPE 24 h" in js_txt
    assert "niceAxisStep" in js_txt
    assert "toUpperCase()" in js_txt
    assert "Autonomia:" in pl_dict["app.footer_meta"]
    assert "Autonomy:" in en_dict["app.footer_meta"]
    assert "./api/mvp/summary" in js_txt and "./api/mvp/refresh" in js_txt
    assert "./api/settings" in js_txt and "./api/history" in js_txt
    assert "./assets/locales/pl.json" in i18n_txt and "./assets/locales/en.json" in i18n_txt
    assert set(pl_dict.keys()) == set(en_dict.keys())
    assert all(isinstance(v, str) and v.strip() for v in pl_dict.values())
    assert all(isinstance(v, str) and v.strip() for v in en_dict.values())


# 11. Multi-zone tariffs (flat/G11/G12/G12w + Polish holidays + Decimal settlement)
def test_multi_zone_tariffs_and_polish_holidays(tmp_path: Path):
    from decimal import Decimal
    from zoneinfo import ZoneInfo

    from app.tariff_engine import build_tariff_profile, resolve_hour_tariff

    zone = ZoneInfo("Europe/Warsaw")
    cfg_g12 = AddonConfig(tariff_currency="PLN", tariff_confirmed=True, flat_export_rate=.35, monthly_fixed_charge=0, tariff_plan="G12", flat_import_rate=Decimal("1.20"), off_peak_import_rate=Decimal("0.60"))
    prof_g12 = build_tariff_profile(cfg_g12, "Europe/Warsaw")
    # Wednesday 2026-11-18: 03:00 off-peak, 10:00 peak, 14:00 off-peak, 19:00 peak, 23:00 off-peak.
    assert resolve_hour_tariff(datetime(2026, 11, 18, 3, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12, cfg_g12)["zone"] == "off_peak"
    assert resolve_hour_tariff(datetime(2026, 11, 18, 10, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12, cfg_g12)["zone"] == "peak"
    assert resolve_hour_tariff(datetime(2026, 11, 18, 14, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12, cfg_g12)["zone"] == "off_peak"
    assert resolve_hour_tariff(datetime(2026, 11, 18, 19, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12, cfg_g12)["zone"] == "peak"
    assert resolve_hour_tariff(datetime(2026, 11, 18, 23, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12, cfg_g12)["zone"] == "off_peak"

    cfg_g12w = AddonConfig(tariff_currency="PLN", tariff_confirmed=True, flat_export_rate=.35, monthly_fixed_charge=0, tariff_plan="G12w", flat_import_rate=Decimal("1.20"), off_peak_import_rate=Decimal("0.60"))
    prof_g12w = build_tariff_profile(cfg_g12w, "Europe/Warsaw")
    # Saturday 2026-11-21 10:00 is off-peak all day.
    assert resolve_hour_tariff(datetime(2026, 11, 21, 10, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12w, cfg_g12w)["zone"] == "off_peak"
    # Polish Independence Day (2026-11-11, Wednesday) 10:00 MUST be off-peak with is_holiday=True!
    hol = resolve_hour_tariff(datetime(2026, 11, 11, 10, 0, tzinfo=zone).astimezone(UTC), zone, prof_g12w, cfg_g12w)
    assert hol["zone"] == "off_peak" and hol["is_holiday"] is True
    assert hol["import_rate"] == Decimal("0.60")

    # End-to-end bill comparison: flat vs G12 vs G12w on identical 56-day demo dataset.
    now = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    demo = DemoHaDataSource(end_time=now, days=56)
    store = MvpStore(tmp_path / "tariff_cmp.sqlite3")
    res_flat = run_mvp_cycle(demo, AddonConfig(tariff_currency="PLN", tariff_confirmed=True, flat_export_rate=.35, monthly_fixed_charge=0, tariff_plan="flat", flat_import_rate=Decimal("1.20")), store, now=now, mode="demo")
    res_g11 = run_mvp_cycle(demo, AddonConfig(tariff_currency="PLN", tariff_confirmed=True, flat_export_rate=.35, monthly_fixed_charge=0, tariff_plan="G11", flat_import_rate=Decimal("1.20")), store, now=now, mode="demo")
    res_g12 = run_mvp_cycle(demo, cfg_g12, store, now=now, mode="demo")
    res_g12w = run_mvp_cycle(demo, cfg_g12w, store, now=now, mode="demo")

    assert res_flat["monthly_bill"]["projected_month_bill"] == res_g11["monthly_bill"]["projected_month_bill"]
    assert res_g12["monthly_bill"]["projected_month_bill"] < res_flat["monthly_bill"]["projected_month_bill"]
    assert res_g12w["monthly_bill"]["projected_month_bill"] < res_g12["monthly_bill"]["projected_month_bill"]
    assert "2026-11-01" in res_g12w["monthly_bill"]["holidays_in_month"]
    assert "2026-11-11" in res_g12w["monthly_bill"]["holidays_in_month"]
    for res in (res_flat, res_g12, res_g12w):
        b = res["monthly_bill"]
        assert b["projected_month_bill"] == pytest.approx(round(b["variable_cost"] + b["fixed_charge"], 2), abs=0.01)


# 12. Topology (battery/devices optional, never fabricated) & Autonomy/Resources
def test_topology_autonomy_and_backward_compat_config(tmp_path: Path):
    from app.source_discovery import build_energy_topology

    # Legacy 0.1.0-mvp.2 options dict (missing language, tariff_plan, off_peak_import_rate).
    legacy_cfg = AddonConfig.from_options_dict({
        "operating_mode": "L0_read_only",
        "compute_threads": 1,
        "forecast_interval_minutes": 30,
        "tariff_currency": "PLN",
        "flat_import_rate": 1.15,
        "flat_export_rate": 0.35,
        "monthly_fixed_charge": 0.0,
        "median_blend_weight": 0.625,
        "duplicate_diff_threshold_pct": 1.5,
        "latitude_deg": 52.23,
        "longitude_deg": 21.01,
        "log_level": "INFO",
    })
    assert legacy_cfg.language == "pl"
    assert legacy_cfg.tariff_plan == "flat"
    assert legacy_cfg.off_peak_import_rate is None and not legacy_cfg.tariff_confirmed

    # Energy Dashboard prefs including device_consumption.
    prefs = {
        "energy_sources": [
            {"type": "grid", "flow_from": [{"stat_energy_from": "sensor.imp"}]},
            {"type": "solar", "stat_energy_from": "sensor.pv"},
        ],
        "device_consumption": [
            {"stat_consumption": "sensor.heat_pump_kwh", "name": "Heat Pump"},
        ],
    }
    cands = parse_energy_prefs(prefs)
    assert any(c.role == "device" and c.entity_id == "sensor.heat_pump_kwh" and c.device_name == "Heat Pump" for c in cands)
    resolved = detect_duplicate_sources(cands, {})
    topo = build_energy_topology(resolved, {}, [])
    by_node = {n["id"]: n for n in topo["nodes"]}
    assert by_node["grid_import"]["configured"] is True
    assert by_node["devices"]["configured"] is True
    assert by_node["battery"]["configured"] is False
    assert "battery" in topo["unconfigured_optional_roles"]

    # Demo cycle checks autonomy payload, 7 readiness gates, N100 resources.
    now = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    store = MvpStore(tmp_path / "auto_mvp.sqlite3")
    summary = run_mvp_cycle(DemoHaDataSource(end_time=now, days=56), legacy_cfg, store, now=now, mode="demo")
    auto = summary["autonomy"]
    assert auto["current_level"] == "L0"
    assert auto["control_enabled"] is False
    assert auto["sent_commands_count"] == 0
    assert len(auto["readiness_gates"]) == 7
    assert all(isinstance(g["passed"], bool) for g in auto["readiness_gates"])
    res = auto["resources"]
    assert res["ram_budget_mb"] == 256
    assert res["ram_peak_budget_mb"] == 512
    assert res["sqlite_size_kb"] >= 0
    assert res["last_cycle_ms"] >= 0

