"""Lightweight 168-hour Intel N100 diagnostic collector and sanitized JSON exporter."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import time
from typing import Any

from custom_components.effihavex_ai.ehx_core.compute_capability import sample_host_pressure
from custom_components.effihavex_ai.ehx_core.n100_diagnostics import sanitize_diagnostic_report


def collect_sample(*, db_path: Path | None = None) -> dict[str, Any]:
    """Capture one low-overhead host pressure and SQLite size snapshot."""
    pressure = sample_host_pressure()
    sizes: dict[str, int] = {}
    if db_path is not None:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{db_path}{suffix}")
            sizes[f"sqlite{suffix or '_main'}_bytes"] = candidate.stat().st_size if candidate.is_file() else 0
    return sanitize_diagnostic_report({
        "sampled_at": datetime.now(UTC).isoformat(),
        "pressure": pressure,
        "storage_sizes": sizes,
        "physical_control_supported": False,
    })


def summarize_jsonl(input_path: Path) -> dict[str, Any]:
    """Aggregate a bounded JSONL soak log into a sanitized summary report."""
    cpu_vals: list[float] = []
    mem_vals: list[float] = []
    db_vals: list[int] = []
    count = 0
    first_ts = last_ts = None
    with input_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            count += 1
            ts = row.get("sampled_at")
            if first_ts is None:
                first_ts = ts
            last_ts = ts
            p = row.get("pressure") or {}
            if isinstance(p.get("cpu_percent"), (int, float)):
                cpu_vals.append(float(p["cpu_percent"]))
            if isinstance(p.get("memory_percent"), (int, float)):
                mem_vals.append(float(p["memory_percent"]))
            sizes = row.get("storage_sizes") or {}
            total_db = sum(int(v) for v in sizes.values() if isinstance(v, int))
            if total_db > 0:
                db_vals.append(total_db)
    summary = {
        "schema_version": 1,
        "samples": count,
        "started_at": first_ts,
        "ended_at": last_ts,
        "cpu_percent": {
            "avg": round(sum(cpu_vals) / len(cpu_vals), 2) if cpu_vals else None,
            "max": round(max(cpu_vals), 2) if cpu_vals else None,
        },
        "memory_percent": {
            "avg": round(sum(mem_vals) / len(mem_vals), 2) if mem_vals else None,
            "max": round(max(mem_vals), 2) if mem_vals else None,
        },
        "storage_growth_bytes": (db_vals[-1] - db_vals[0]) if len(db_vals) >= 2 else None,
        "physical_control_supported": False,
        "note": "Sanitized diagnostic summary; contains no credentials, tokens, or location coordinates.",
    }
    return sanitize_diagnostic_report(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sample = sub.add_parser("sample", help="Append samples to a JSONL soak log")
    p_sample.add_argument("--out", type=Path, required=True)
    p_sample.add_argument("--db", type=Path, default=None)
    p_sample.add_argument("--count", type=int, default=1)
    p_sample.add_argument("--interval-s", type=float, default=60.0)

    p_sum = sub.add_parser("summarize", help="Export a sanitized JSON summary")
    p_sum.add_argument("--input", type=Path, required=True)
    p_sum.add_argument("--out", type=Path, default=None)

    args = parser.parse_args()
    if args.cmd == "sample":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        for i in range(max(1, args.count)):
            row = collect_sample(db_path=args.db)
            with args.out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            if i + 1 < args.count:
                time.sleep(max(0.1, args.interval_s))
    else:
        summary = summarize_jsonl(args.input)
        text = json.dumps(summary, indent=2) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        else:
            print(text, end="")


if __name__ == "__main__":
    main()
