"""HAOS P0 offline persistence tests, using the core bundled in the add-on."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

from app.store import MvpStore  # noqa: E402


ZONE = ZoneInfo("Europe/Warsaw")
DAY, HOUR = timedelta(days=1), timedelta(hours=1)
START = datetime(2026, 1, 1, tzinfo=ZONE).astimezone(UTC)


def issue(instant=START, value=1.0, mode="supervisor"):
    tomorrow = instant.astimezone(ZONE).date() + DAY
    start = datetime.combine(tomorrow, datetime.min.time(), ZONE).astimezone(UTC)
    stop = datetime.combine(tomorrow + DAY, datetime.min.time(), ZONE).astimezone(UTC)
    hours = (stop - start) // HOUR
    return {
        "mode": mode, "is_demo": mode == "demo", "time_zone": ZONE.key,
        "generated_at": instant.isoformat(), "issued_at": instant.isoformat(),
        "observation_cutoff": instant.replace(minute=0, second=0, microsecond=0).isoformat(),
        "primary_sources": {"import": "sensor.grid"},
        "source_revision": "s1", "configuration_revision": "c1", "model_revision": "m1",
        "settings_revision": 0, "availability": {"state": "fresh"},
        "yesterday_observer_check": {"value_kwh": 0.0},
        "tomorrow_forecast": {
            "status": "ready", "target_date": tomorrow.isoformat(), "total_p50_kwh": hours * value,
            "hourly": [{"start": (start + i * HOUR).isoformat(), "p50_kwh": value} for i in range(hours)],
        },
        "accuracy_evaluation": {"horizons": {"hourly": {"local_model": {"count": 1, "wape_pct": 5}}}},
    }


def test_v3_migrates_twice_without_promoting_legacy_snapshots(tmp_path):
    db = tmp_path / "v3.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE mvp_runs (
                run_id INTEGER PRIMARY KEY AUTOINCREMENT, generated_at TEXT NOT NULL, mode TEXT NOT NULL,
                operating_mode TEXT NOT NULL, time_zone TEXT NOT NULL, primary_import_entity TEXT,
                tomorrow_kwh_p50 REAL, projected_month_bill REAL, currency TEXT, model_wape_hourly_pct REAL,
                baseline_wape_hourly_pct REAL, payload_json TEXT NOT NULL
            ) STRICT;
            INSERT INTO mvp_runs(generated_at, mode, operating_mode, time_zone, payload_json)
            VALUES ('2026-01-01T10:00:00+00:00','supervisor','L0_read_only','Europe/Warsaw','{"old":true}');
            CREATE TABLE forecast_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL, issued_at TEXT NOT NULL,
                target_date TEXT NOT NULL, horizon_hours INTEGER NOT NULL, total_p10_kwh REAL,
                total_p50_kwh REAL, total_p90_kwh REAL, hourly_json TEXT NOT NULL,
                FOREIGN KEY(run_id) REFERENCES mvp_runs(run_id) ON DELETE CASCADE
            ) STRICT;
            INSERT INTO forecast_snapshots VALUES (1,1,'2026-01-01T10:00:00+00:00','2026-01-02',24,0,24,30,'[]');
            CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL) STRICT;
            INSERT INTO app_settings VALUES ('language','en','2026-01-01T10:00:00+00:00');
            PRAGMA user_version=3;
        """)
    for _ in range(2):
        store = MvpStore(db)
        assert store.check_integrity()["schema_version"] == 4
        assert store.get_setting("language") == "en"
        assert store.latest_run()["old"]
        assert store.latest_run("supervisor", 0) is None
        assert store.list_recent_forecasts()[0]["total_p50_kwh"] == 24
        assert not store.list_issued_forecasts()


def test_settings_cache_modes_and_redacted_denials(tmp_path):
    db = tmp_path / "store.db"
    store = MvpStore(db)
    assert store.settings_revision() == store.denial_count() == 0
    assert store.increment_denials() == 1
    store.set_setting("language", "en")
    successful = store.save_run(issue())
    unavailable = issue(START + HOUR)
    unavailable["yesterday_observer_check"] = None
    unavailable["tomorrow_forecast"] = {}
    latest = store.save_run(unavailable)
    demo = store.save_run(issue(mode="demo"))
    store = MvpStore(db)
    assert store.increment_denials() == 2
    assert store.latest_success("supervisor", 0)["run_id"] == successful
    assert store.latest_run("supervisor", 0)["run_id"] == latest
    assert store.latest_run("demo", 0)["run_id"] == demo
    assert [r["run_id"] for r in store.list_accuracy_trend(30, "supervisor", 0)] == [successful, latest]
    revision = store.update_settings({"import": "sensor.changed", "export": None})
    assert revision == 1 and store.settings_revision("demo") == 0
    assert store.get_setting("import") == "sensor.changed"
    assert store.latest_run("supervisor", revision) is None
    assert store.latest_success("supervisor", revision) is None
    assert store.list_accuracy_trend(30, "supervisor", revision) == []
    assert store.update_settings({"import": None}) == 2
    assert store.get_setting("import") is None
    assert MvpStore(db).get_setting("language") == "en"


def test_half_hour_issues_survive_restart_pruning_and_extra_refreshes(tmp_path):
    db = tmp_path / "days.db"
    store = MvpStore(db)
    with closing(sqlite3.connect(db)) as monitor:
        assert monitor.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        for day in range(30):
            first = START + day * DAY + timedelta(seconds=37)
            store.save_run(issue(first))
            for slot in range(48):
                store.save_run(issue(first + slot * HOUR / 2 + timedelta(seconds=12), value=9))
        assert monitor.execute("SELECT COUNT(*) FROM mvp_runs").fetchone()[0] == 500
    store = MvpStore(db)
    ledger = store.list_issued_forecasts()
    assert len(ledger) == 30
    assert all(r["total_p50_kwh"] == 24 and r["issued_at"].endswith("37+00:00") for r in ledger)
    assert all(r["observation_cutoff"] != r["issued_at"] for r in ledger)
    assert all((r["source_revision"], r["configuration_revision"], r["model_revision"]) == ("s1", "c1", "m1")
               for r in ledger)
    observations = {int((START + DAY + i * HOUR).timestamp()): 2 for i in range(30 * 24)}
    now = issue(START + 30 * DAY)
    report = store.issued_accuracy(now, observations)
    assert report["kind"] == "as_issued"
    assert (report["count"], report["wape_pct"], report["bias_pct"]) == (29, 50.0, -50.0)
    observations.pop(int((START + DAY).timestamp()))
    assert store.issued_accuracy(now, observations)["count"] == 28
    for key in ("source_revision", "configuration_revision", "model_revision"):
        assert store.issued_accuracy({**now, key: "changed"}, observations)["count"] == 0
    assert store.issued_accuracy(issue(START + 30 * DAY, mode="demo"), observations)["count"] == 0
    for day in range(30, 150):
        store.save_run(issue(START + day * DAY))
    assert 29 <= len(store.list_issued_forecasts()) < 150


@pytest.mark.parametrize(("day", "hours"), [((3, 28), 23), ((10, 24), 25)])
def test_issued_days_require_complete_hours_and_real_issue_before_target(tmp_path, day, hours):
    store = MvpStore(tmp_path / "dst.db")
    instant = datetime(2026, *day, 10, 35, tzinfo=ZONE).astimezone(UTC)
    row = issue(instant)
    points = row["tomorrow_forecast"]["hourly"]
    assert len(points) == hours
    for mutation in (
        {"issued_at": None}, {"issued_at": points[0]["start"]}, {"issued_at": "2026-03-28T10:00:00"},
        {"observation_cutoff": (instant + HOUR).isoformat()}, {"source_revision": ""},
        {"availability": {"state": "stale"}},
        {"tomorrow_forecast": {**row["tomorrow_forecast"], "status": "insufficient_history"}},
        {"tomorrow_forecast": {**row["tomorrow_forecast"], "hourly": points[:-1] + points[:1]}},
    ):
        store.save_run({**row, **mutation})
    assert store.list_issued_forecasts() == []
    store.save_run(row)
    store.save_run({**row, "model_revision": "m2"})
    assert len(store.list_issued_forecasts()) == 2
    zero = {int(datetime.fromisoformat(p["start"]).timestamp()): 0 for p in points}
    report = store.issued_accuracy(issue(instant + 2 * DAY), zero)
    assert report["count"] == 1 and report["wape_pct"] is report["bias_pct"] is None


def test_archived_forecast_scored_only_after_completion_in_pipeline(tmp_path):
    from app.config import AddonConfig
    from app.mvp_pipeline import run_mvp_cycle
    from app.supervisor_client import DemoHaDataSource

    def cycle(instant):
        return run_mvp_cycle(
            DemoHaDataSource(end_time=instant), AddonConfig(), MvpStore(tmp_path / "demo.db"),
            now=instant, mode="demo",
        )

    start = START + timedelta(minutes=31, seconds=17)
    first = cycle(start)
    assert first["issued_accuracy"]["count"] == 0
    assert cycle(start + DAY)["issued_accuracy"]["count"] == 0
    measured = cycle(start + 2 * DAY)
    assert measured["issued_accuracy"]["count"] == 1
    assert measured["issued_accuracy"]["wape_pct"] is not None
    restarted = MvpStore(tmp_path / "demo.db")
    assert restarted.list_issued_forecasts() == []
    assert restarted.list_issued_forecasts("demo")[-1]["issued_at"] == first["issued_at"]
