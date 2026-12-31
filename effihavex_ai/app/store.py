"""Dedicated SQLite persistence for the HAOS Add-on MVP (separate from custom_components).

WAL mode, STRICT tables, 500 diagnostic runs. Schema v4 keeps immutable
day-ahead evidence independently of refresh frequency. Legacy runs are
preserved for inspection, never promoted to issued evidence or cache v4.
"""

from __future__ import annotations

from contextlib import closing
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
import json
from math import fsum, isfinite
from pathlib import Path
import sqlite3
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.temporal import as_utc, local_day

_SCHEMA_VERSION = 4
_MAX_RUNS = 500
_MAX_ISSUES_PER_MODE = 120
_HOUR = timedelta(hours=1)

_DDL = """
CREATE TABLE IF NOT EXISTS mvp_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    operating_mode TEXT NOT NULL,
    time_zone TEXT NOT NULL,
    primary_import_entity TEXT,
    tomorrow_kwh_p50 REAL,
    projected_month_bill REAL,
    currency TEXT,
    model_wape_hourly_pct REAL,
    baseline_wape_hourly_pct REAL,
    payload_json TEXT NOT NULL,
    settings_revision INTEGER
) STRICT;

CREATE TABLE IF NOT EXISTS forecast_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    issued_at TEXT NOT NULL,
    target_date TEXT NOT NULL,
    horizon_hours INTEGER NOT NULL,
    total_p10_kwh REAL,
    total_p50_kwh REAL,
    total_p90_kwh REAL,
    hourly_json TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES mvp_runs(run_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS accuracy_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    evaluated_at TEXT NOT NULL,
    granularity TEXT NOT NULL,
    model_name TEXT NOT NULL,
    sample_count INTEGER NOT NULL,
    wape_pct REAL,
    mae_kwh REAL,
    rmse_kwh REAL,
    bias_kwh REAL,
    bias_pct REAL,
    FOREIGN KEY(run_id) REFERENCES mvp_runs(run_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS source_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    entity_id TEXT NOT NULL,
    role TEXT NOT NULL,
    provenance TEXT NOT NULL,
    excluded_duplicate INTEGER NOT NULL,
    duplicate_of TEXT,
    profile_diff_pct REAL,
    status TEXT NOT NULL,
    raw_completeness_pct REAL,
    effective_completeness_pct REAL,
    natural_night_sleep_hours INTEGER NOT NULL,
    real_gap_hours INTEGER NOT NULL,
    counter_drop_count INTEGER NOT NULL,
    note TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES mvp_runs(run_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS local_counters (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL CHECK(value >= 0)
) STRICT;

CREATE TABLE IF NOT EXISTS last_observed (
    mode TEXT PRIMARY KEY,
    settings_revision INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    payload_json TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS day_ahead_issues (
    mode TEXT NOT NULL,
    model_revision TEXT NOT NULL,
    target_date TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    observation_cutoff TEXT NOT NULL,
    time_zone TEXT NOT NULL,
    import_entity TEXT NOT NULL,
    source_revision TEXT NOT NULL,
    configuration_revision TEXT NOT NULL,
    total_p50_kwh REAL NOT NULL,
    hourly_json TEXT NOT NULL,
    PRIMARY KEY (mode, model_revision, target_date)
) STRICT;
CREATE INDEX IF NOT EXISTS idx_issues_by_day ON day_ahead_issues(mode, target_date DESC);

CREATE INDEX IF NOT EXISTS idx_mvp_runs_generated_at ON mvp_runs(generated_at DESC);
CREATE INDEX IF NOT EXISTS idx_forecast_target_date ON forecast_snapshots(target_date);
CREATE INDEX IF NOT EXISTS idx_accuracy_run ON accuracy_metrics(run_id);
CREATE INDEX IF NOT EXISTS idx_source_status_run ON source_status(run_id);
"""


def _instant(value: str) -> datetime:
    return as_utc(datetime.fromisoformat(value))


def _eligible_issue(summary: dict[str, Any]) -> tuple | None:
    """Only complete forecasts actually issued on local D-1 are admissible.

    The first such issue persisted per mode, model revision and local target
    date wins, even if a later refresh changes sources or settings. Only
    matching revisions may be compared with the current observed imports.
    """
    try:
        mode = summary["mode"]
        if summary["availability"]["state"] != "fresh":
            return None
        model, source, config = (summary[k] for k in ("model_revision", "source_revision", "configuration_revision"))
        meter = summary["primary_sources"]["import"]
        if not all(isinstance(s, str) and s.strip() for s in (meter, model, source, config)):
            return None
        zone = ZoneInfo(summary["time_zone"])
        issued = _instant(summary["issued_at"])
        cutoff = _instant(summary["observation_cutoff"])
        forecast = summary["tomorrow_forecast"]
        if forecast["status"] != "ready":
            return None
        target = date.fromisoformat(forecast["target_date"])
        if (issued.astimezone(zone).date() + timedelta(days=1) != target
                or cutoff > issued or cutoff.minute or cutoff.second or cutoff.microsecond):
            return None
        window = local_day(target, zone)
        hourly = forecast["hourly"]
        if len(hourly) * _HOUR != window.duration:
            return None
        for i, point in enumerate(hourly):
            value = point["p50_kwh"]
            if _instant(point["start"]) != window.start + i * _HOUR or not isfinite(value) or value < 0:
                return None
        total = forecast["total_p50_kwh"]
        if (not isfinite(total) or total < 0 or
                abs(total - fsum(p["p50_kwh"] for p in hourly)) > 0.005001):
            return None
        return (mode, model, target.isoformat(), issued.isoformat(), cutoff.isoformat(),
                zone.key, meter, source, config, total, json.dumps(hourly, separators=(",", ":")))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


class MvpStore:
    """Lightweight WAL SQLite store for MVP forecasts, accuracy metrics, source status and settings."""

    def __init__(self, db_path: Path | str) -> None:
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=5.0)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if ver > _SCHEMA_VERSION:
                raise RuntimeError(
                    f"Unsupported MVP SQLite schema version {ver} (supported <= {_SCHEMA_VERSION})"
                )
            with conn:
                conn.executescript("BEGIN IMMEDIATE;\n" + _DDL)
                if 1 <= ver < 2:
                    cols = {row[1] for row in conn.execute("PRAGMA table_info(accuracy_metrics)").fetchall()}
                    if "bias_pct" not in cols:
                        conn.execute("ALTER TABLE accuracy_metrics ADD COLUMN bias_pct REAL")
                if ver < 4 and "settings_revision" not in {r[1] for r in conn.execute("PRAGMA table_info(mvp_runs)")}:
                    conn.execute("ALTER TABLE mvp_runs ADD COLUMN settings_revision INTEGER")
                if ver < _SCHEMA_VERSION:
                    conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    def get_setting(self, key: str) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (str(key),)).fetchone()
        return str(row[0]) if row is not None else None

    def set_setting(self, key: str, value: str) -> None:
        """Store a presentation preference without invalidating forecasts."""
        with closing(self._connect()) as conn, conn:
            self._write_settings(conn, {key: value})

    @staticmethod
    def _write_settings(conn: sqlite3.Connection, updates: Mapping[str, str | None]) -> None:
        now = datetime.now(UTC).isoformat()
        for key, value in updates.items():
            if value is None:
                conn.execute("DELETE FROM app_settings WHERE key=?", (key,))
            else:
                conn.execute(
                    """INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
                       ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                    (key, value, now),
                )

    def _counter(self, name: str) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM local_counters WHERE name=?", (name,)).fetchone()
        return int(row[0]) if row else 0

    def settings_revision(self, mode: str = "supervisor") -> int:
        return self._counter(f"revision:{mode}")

    def update_settings(self, updates: Mapping[str, str | None], mode: str = "supervisor") -> int:
        """Commit validated edits and invalidate dependent caches atomically."""
        with closing(self._connect()) as conn, conn:
            self._write_settings(conn, updates)
            return conn.execute(
                """INSERT INTO local_counters VALUES (?, 1)
                   ON CONFLICT(name) DO UPDATE SET value=value+1 RETURNING value""",
                (f"revision:{mode}",),
            ).fetchone()[0]

    def denial_count(self) -> int:
        return self._counter("denials")

    def increment_denials(self) -> int:
        """One saturating counter only. Never persist arguments, paths or identities."""
        with closing(self._connect()) as conn, conn:
            return conn.execute(
                """INSERT INTO local_counters VALUES ('denials', 1)
                   ON CONFLICT(name) DO UPDATE SET value=min(value+1, 2147483647) RETURNING value"""
            ).fetchone()[0]

    def db_size_kb(self) -> float:
        total_bytes = 0
        for candidate in (self._path, Path(f"{self._path}-wal"), Path(f"{self._path}-shm")):
            try:
                if candidate.is_file():
                    total_bytes += candidate.stat().st_size
            except OSError:
                pass
        return round(total_bytes / 1024.0, 1)

    def tariff_history(self, mode: str, month: str) -> list[dict]:
        history = json.loads(self.get_setting(f"{mode}:monthly_reports") or "[]")
        return [r for r in history if r["month"] < month][:12]

    def save_run(self, summary: dict[str, Any]) -> int:
        generated_at = str(summary.get("generated_at") or datetime.now(UTC).isoformat())
        mode = summary.get("mode", "supervisor")
        if mode not in ("supervisor", "demo") or summary.get("is_demo", False) is not (mode == "demo"):
            raise ValueError("Inconsistent source mode")
        revision = summary.get("settings_revision")
        payload = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
        issue = _eligible_issue(summary)
        forecast = summary.get("tomorrow_forecast") or {}
        bill = summary.get("monthly_bill") or {}
        eval_info = summary.get("accuracy_evaluation") or {}
        hourly_eval = (eval_info.get("horizons") or {}).get("hourly") or {}
        local_h = hourly_eval.get("local_model") or {}
        base_h = hourly_eval.get("week_ago_baseline") or {}
        primary_import = (summary.get("primary_sources") or {}).get("import")

        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                """
                INSERT INTO mvp_runs (
                    generated_at, mode, operating_mode, time_zone, primary_import_entity,
                    tomorrow_kwh_p50, projected_month_bill, currency,
                    model_wape_hourly_pct, baseline_wape_hourly_pct, payload_json, settings_revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    generated_at,
                    mode,
                    str((summary.get("safety") or {}).get("operating_mode", "L0_read_only")),
                    str(summary.get("time_zone", "UTC")),
                    str(primary_import) if primary_import else None,
                    forecast.get("total_p50_kwh"),
                    bill.get("projected_month_bill"),
                    bill.get("currency"),
                    local_h.get("wape_pct"),
                    base_h.get("wape_pct"),
                    payload,
                    revision,
                ),
            )
            run_id = int(cur.lastrowid)

            # Freeze only the first complete, comparable simulation each month.
            # Later changes in prices must not rewrite earlier reports.
            report = summary.get("tariff_comparison") or {}
            if report.get("saving") is not None:
                key = f"{mode}:monthly_reports"
                record = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
                history = json.loads(record[0]) if record else []
                if not any(r["month"] == report["month"] for r in history):
                    history.append({**report, "generated_at": generated_at, "import_entity": primary_import})
                    history.sort(key=lambda r: r["month"], reverse=True)
                    self._write_settings(conn, {key: json.dumps(history[:13])})

            if revision is not None and (summary.get("yesterday_observer_check") or {}).get("value_kwh") is not None:
                conn.execute(
                    """INSERT INTO last_observed VALUES (?, ?, ?, ?)
                       ON CONFLICT(mode) DO UPDATE SET settings_revision=excluded.settings_revision,
                           run_id=excluded.run_id, payload_json=excluded.payload_json""",
                    (mode, revision, run_id, payload),
                )

            if issue is not None:
                inserted = conn.execute(
                    """INSERT INTO day_ahead_issues VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(mode, model_revision, target_date) DO NOTHING""",
                    issue,
                )
                if inserted.rowcount:
                    conn.execute(
                        """DELETE FROM day_ahead_issues WHERE rowid IN (
                               SELECT rowid FROM day_ahead_issues WHERE mode=?
                               ORDER BY target_date DESC, issued_at DESC LIMIT -1 OFFSET ?
                           )""",
                        (mode, _MAX_ISSUES_PER_MODE),
                    )

            if forecast.get("target_date") and isinstance(forecast.get("hourly"), list):
                conn.execute(
                    """
                    INSERT INTO forecast_snapshots (
                        run_id, issued_at, target_date, horizon_hours,
                        total_p10_kwh, total_p50_kwh, total_p90_kwh, hourly_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        summary.get("issued_at") or generated_at,
                        str(forecast["target_date"]),
                        len(forecast["hourly"]),
                        forecast.get("total_p10_kwh"),
                        forecast.get("total_p50_kwh"),
                        forecast.get("total_p90_kwh"),
                        json.dumps(forecast["hourly"], ensure_ascii=False, separators=(",", ":")),
                    ),
                )

            horizons = eval_info.get("horizons") or {}
            if isinstance(horizons, dict):
                for gran, block in horizons.items():
                    if not isinstance(block, dict):
                        continue
                    for model_key in ("local_model", "week_ago_baseline"):
                        m = block.get(model_key)
                        if not isinstance(m, dict):
                            continue
                        conn.execute(
                            """
                            INSERT INTO accuracy_metrics (
                                run_id, evaluated_at, granularity, model_name,
                                sample_count, wape_pct, mae_kwh, rmse_kwh, bias_kwh, bias_pct
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                run_id,
                                generated_at,
                                str(gran),
                                model_key,
                                int(m.get("count") or 0),
                                m.get("wape_pct"),
                                m.get("mae_kwh"),
                                m.get("rmse_kwh"),
                                m.get("bias_kwh"),
                                m.get("bias_pct"),
                            ),
                        )

            for src in summary.get("sources") or ():
                if not isinstance(src, dict):
                    continue
                q = src.get("quality") or {}
                conn.execute(
                    """
                    INSERT INTO source_status (
                        run_id, entity_id, role, provenance, excluded_duplicate,
                        duplicate_of, profile_diff_pct, status,
                        raw_completeness_pct, effective_completeness_pct,
                        natural_night_sleep_hours, real_gap_hours, counter_drop_count, note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        str(src.get("entity_id", "")),
                        str(src.get("role", "")),
                        str(src.get("provenance", "")),
                        1 if src.get("excluded_duplicate") else 0,
                        src.get("duplicate_of"),
                        src.get("profile_diff_pct"),
                        str(q.get("status", "unknown")),
                        q.get("raw_completeness_pct"),
                        q.get("effective_completeness_pct"),
                        int(q.get("natural_night_sleep_hours") or 0),
                        int(q.get("real_gap_hours") or 0),
                        int(q.get("counter_drop_count") or 0),
                        str(q.get("note", "")),
                    ),
                )

            # Bounded retention: keep most recent _MAX_RUNS rows.
            conn.execute(
                """
                DELETE FROM mvp_runs
                WHERE run_id <= (
                    SELECT run_id FROM mvp_runs ORDER BY run_id DESC LIMIT 1 OFFSET ?
                )
                """,
                (_MAX_RUNS,),
            )
        return run_id

    def latest_run(self, mode: str | None = None, revision: int | None = None) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """SELECT run_id, payload_json FROM mvp_runs
                   WHERE (? IS NULL OR mode=?) AND (? IS NULL OR settings_revision=?)
                   ORDER BY run_id DESC LIMIT 1""",
                (mode, mode, revision, revision),
            ).fetchone()
        return {**json.loads(row[1]), "run_id": row[0]} if row else None

    def latest_success(self, mode: str, revision: int) -> dict[str, Any] | None:
        """Last run with a measured day, retained across missing-data cycles."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT run_id, payload_json FROM last_observed WHERE mode=? AND settings_revision=?",
                (mode, revision),
            ).fetchone()
        return {**json.loads(row[1]), "run_id": row[0]} if row else None

    def list_issued_forecasts(self, mode: str = "supervisor") -> list[dict[str, Any]]:
        """Eligible day-ahead ledger only. Per-run snapshots remain diagnostic."""
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """SELECT target_date, model_revision, issued_at, observation_cutoff, time_zone,
                          import_entity, source_revision, configuration_revision, total_p50_kwh
                   FROM day_ahead_issues WHERE mode=? ORDER BY target_date DESC""", (mode,),
            )
            return [dict(row) for row in rows]

    def issued_accuracy(
        self, summary: dict[str, Any], observations: Mapping[int, float | None],
    ) -> dict[str, Any]:
        """Daily WAPE and signed bias on matching, fully observed, closed local days."""
        metrics = {"kind": "as_issued", "count": 0, "wape_pct": None, "bias_pct": None}
        if not observations or not summary.get("observation_cutoff"):
            return metrics
        cutoff = _instant(summary["observation_cutoff"])
        zone = ZoneInfo(summary["time_zone"])
        denominator = absolute_error = signed_error = 0.0
        for row in self.list_issued_forecasts(summary["mode"]):
            if (row["time_zone"] != zone.key
                    or row["import_entity"] != (summary.get("primary_sources") or {}).get("import")
                    or any(row[k] != summary.get(k)
                           for k in ("model_revision", "source_revision", "configuration_revision"))):
                continue
            window = local_day(date.fromisoformat(row["target_date"]), zone)
            if window.end > cutoff:
                continue
            values = [observations.get(t) for t in range(int(window.start.timestamp()), int(window.end.timestamp()), 3600)]
            if any(v is None or not isfinite(v) or v < 0 for v in values):
                continue
            actual = fsum(values)
            error = row["total_p50_kwh"] - actual
            denominator += actual
            absolute_error += abs(error)
            signed_error += error
            metrics["count"] += 1
        if denominator:
            metrics["wape_pct"] = round(100 * absolute_error / denominator, 2)
            metrics["bias_pct"] = round(100 * signed_error / denominator, 2)
        return metrics

    def list_recent_forecasts(self, limit: int = 14) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT run_id, issued_at, target_date, horizon_hours,
                       total_p10_kwh, total_p50_kwh, total_p90_kwh
                FROM forecast_snapshots ORDER BY id DESC LIMIT ?
                """,
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [
            {
                "run_id": r[0], "issued_at": r[1], "target_date": r[2],
                "horizon_hours": r[3], "total_p10_kwh": r[4], "total_p50_kwh": r[5], "total_p90_kwh": r[6],
            }
            for r in rows
        ]

    def list_accuracy_history(self, limit: int = 60) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT run_id, evaluated_at, granularity, model_name,
                       sample_count, wape_pct, mae_kwh, rmse_kwh, bias_kwh, bias_pct
                FROM accuracy_metrics ORDER BY id DESC LIMIT ?
                """,
                (max(1, min(500, int(limit))),),
            ).fetchall()
        return [
            {
                "run_id": r[0], "evaluated_at": r[1], "granularity": r[2], "model_name": r[3],
                "sample_count": r[4], "wape_pct": r[5], "mae_kwh": r[6], "rmse_kwh": r[7],
                "bias_kwh": r[8], "mbe_kwh": r[8], "bias_pct": r[9],
            }
            for r in rows
        ]

    def list_accuracy_trend(
        self, limit: int = 30, mode: str | None = None, revision: int | None = None,
    ) -> list[dict[str, Any]]:
        """Per-run historical backtests. Never interpreted as issued evidence."""
        safe_limit = max(1, min(200, int(limit)))
        with closing(self._connect()) as conn:
            run_ids = [
                int(r[0])
                for r in conn.execute(
                    """SELECT run_id FROM mvp_runs
                       WHERE (? IS NULL OR mode=?) AND (? IS NULL OR settings_revision=?)
                           AND EXISTS (SELECT 1 FROM accuracy_metrics a WHERE a.run_id=mvp_runs.run_id)
                       ORDER BY run_id DESC LIMIT ?""",
                    (mode, mode, revision, revision, safe_limit),
                ).fetchall()
            ]
            if not run_ids:
                return []
            placeholders = ",".join("?" for _ in run_ids)
            rows = conn.execute(
                f"""
                SELECT run_id, evaluated_at, granularity, model_name,
                       wape_pct, bias_kwh, bias_pct
                FROM accuracy_metrics
                WHERE run_id IN ({placeholders})
                ORDER BY run_id ASC
                """,
                run_ids,
            ).fetchall()
        grouped: dict[int, dict[str, Any]] = {}
        for run_id, evaluated_at, gran, model_name, wape_pct, bias_kwh, bias_pct in rows:
            entry = grouped.setdefault(
                int(run_id),
                {
                    "run_id": int(run_id),
                    "evaluated_at": evaluated_at,
                    "wape_1h_pct": None,
                    "baseline_wape_1h_pct": None,
                    "wape_4h_pct": None,
                    "wape_24h_pct": None,
                    "bias_pct": None,
                    "mbe_kwh": None,
                },
            )
            if model_name == "local_model":
                if gran == "hourly":
                    entry["wape_1h_pct"] = wape_pct
                elif gran == "block_4h":
                    entry["wape_4h_pct"] = wape_pct
                elif gran == "daily":
                    entry["wape_24h_pct"] = wape_pct
                    entry["bias_pct"] = bias_pct
                    entry["mbe_kwh"] = bias_kwh
            elif model_name == "week_ago_baseline" and gran == "hourly":
                entry["baseline_wape_1h_pct"] = wape_pct
        return [grouped[k] for k in sorted(grouped)]

    def list_source_status(self, *, run_id: int | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            if run_id is None:
                latest = conn.execute("SELECT MAX(run_id) FROM mvp_runs").fetchone()[0]
                if latest is None:
                    return []
                run_id = int(latest)
            rows = conn.execute(
                """
                SELECT entity_id, role, provenance, excluded_duplicate, duplicate_of,
                       profile_diff_pct, status, raw_completeness_pct, effective_completeness_pct,
                       natural_night_sleep_hours, real_gap_hours, counter_drop_count, note
                FROM source_status WHERE run_id = ? ORDER BY role, entity_id
                """,
                (run_id,),
            ).fetchall()
        return [
            {
                "entity_id": r[0], "role": r[1], "provenance": r[2],
                "excluded_duplicate": bool(r[3]), "duplicate_of": r[4],
                "profile_diff_pct": r[5], "status": r[6],
                "raw_completeness_pct": r[7], "effective_completeness_pct": r[8],
                "natural_night_sleep_hours": r[9], "real_gap_hours": r[10],
                "counter_drop_count": r[11], "note": r[12],
            }
            for r in rows
        ]

    def check_integrity(self) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
            res = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        return {"schema_version": ver, "integrity_ok": res == "ok", "detail": res}
