"""Porównaj ręcznie pobrane raporty L0 na komputerze operatora, bez połączenia z HA."""
from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path


def summarize(report):
    """Emit only verified numeric fields. Never include a path, label or identifier."""
    if (not isinstance(report, dict) or report.get("schema_version") != 1
            or report.get("mode") != "monitor" or not report.get("enabled")):
        raise ValueError("Oczekiwano raportu L0 z monitorowania")
    safety = report["safety"]
    timing = report["timings"]
    days = (report.get("history") or {}).get("days") or []

    def number(x):
        return x if type(x) in (float, int) and isfinite(x) and x >= 0 else None

    values = {
        "okres_s": number(safety.get("observation_seconds")),
        "wyslane": number(safety.get("physical_dispatches")),
        "zablokowane": number(safety.get("blocked_dispatches")),
        "kolejka": number(report.get("pending")),
        "odczyty": number(timing.get("queries")),
        "historia_ms": number(timing.get("history_ms")),
        "nasluch": number(timing.get("listeners")),
        "pokrycie_ostatniej_doby": number(days[-1].get("coverage")) if days else None,
    }
    # Missing counters are never treated as proof of zero.
    values["sprawdz"] = (
        values["wyslane"] != 0 or values["zablokowane"] != 0 or report.get("physical_control_supported") is not False
        or report.get("hardware_qualified") is not False or report.get("effective_autonomy") != "l0"
        or values["kolejka"] != 0 or values["nasluch"] != 1 or report.get("last_error") is not None
    )
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    for idx, path in enumerate(parser.parse_args().reports, 1):
        try:
            if path.stat().st_size > 512_000:
                raise ValueError
            row = summarize(json.loads(path.read_bytes()))
        except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError):
            raise SystemExit(f"Raport {idx} niezgodny lub niedostępny") from None
        print(json.dumps({"pomiar": idx, **row}, allow_nan=False))


if __name__ == "__main__":
    main()
