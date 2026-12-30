"""Dedicated SQLite persistence for the HAOS Add-on MVP (separate from custom_components).

WAL mode, STRICT tables, PRAGMA user_version = 3, bounded retention (500 runs).
Supports idempotent additive migration from v1 and v2 to v3 (adds ``app_settings``).
"""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
from typing import Any

_SCHEMA_VERSION = 3
_MAX_RUNS = 500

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
    payload_json TEXT NOT NULL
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

CREATE INDEX IF NOT EXISTS idx_mvp_runs_generated_at ON mvp_runs(generated_at DESC);
CREATE INDEX IF NOT EXISTS idx_forecast_target_date ON forecast_snapshots(target_date);
CREATE INDEX IF NOT EXISTS idx_accuracy_run ON accuracy_metrics(run_id);
CREATE INDEX IF NOT EXISTS idx_source_status_run ON source_status(run_id);
"""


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
                conn.executescript(_DDL)
                if 1 <= ver < 2:
                    cols = {row[1] for row in conn.execute("PRAGMA table_info(accuracy_metrics)").fetchall()}
                    if "bias_pct" not in cols:
                        conn.execute("ALTER TABLE accuracy_metrics ADD COLUMN bias_pct REAL")
                if ver < _SCHEMA_VERSION:
                    conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    def get_setting(self, key: str) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (str(key),)).fetchone()
        return str(row[0]) if row is not None else None

    def set_setting(self, key: str, value: str) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (str(key), str(value), now_iso),
            )

    def db_size_kb(self) -> float:
        total_bytes = 0
        for candidate in (self._path, Path(f"{self._path}-wal"), Path(f"{self._path}-shm")):
            try:
                if candidate.is_file():
                    total_bytes += candidate.stat().st_size
            except OSError:
                pass
        return round(total_bytes / 1024.0, 1)

    def save_run(self, summary: dict[str, Any]) -> int:
        generated_at = str(summary.get("generated_at") or datetime.now(UTC).isoformat())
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
                    model_wape_hourly_pct, baseline_wape_hourly_pct, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    generated_at,
                    str(summary.get("mode", "supervisor")),
                    str((summary.get("safety") or {}).get("operating_mode", "L0_read_only")),
                    str(summary.get("time_zone", "UTC")),
                    str(primary_import) if primary_import else None,
                    forecast.get("total_p50_kwh"),
                    bill.get("projected_month_bill"),
                    bill.get("currency"),
                    local_h.get("wape_pct"),
                    base_h.get("wape_pct"),
                    json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
                ),
            )
            run_id = int(cur.lastrowid)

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
                        generated_at,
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
                WHERE run_id NOT IN (
                    SELECT run_id FROM mvp_runs ORDER BY run_id DESC LIMIT ?
                )
                """,
                (_MAX_RUNS,),
            )
        return run_id

    def latest_run(self) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT run_id, payload_json FROM mvp_runs ORDER BY run_id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        data = json.loads(row[1])
        data["run_id"] = int(row[0])
        return data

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

    def list_accuracy_trend(self, limit: int = 30) -> list[dict[str, Any]]:
        """Return chronological per-run accuracy snapshots (oldest -> newest)."""
        safe_limit = max(1, min(200, int(limit)))
        with closing(self._connect()) as conn:
            run_ids = [
                int(r[0])
                for r in conn.execute(
                    "SELECT DISTINCT run_id FROM accuracy_metrics ORDER BY run_id DESC LIMIT ?",
                    (safe_limit,),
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
