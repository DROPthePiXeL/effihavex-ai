"""Conservative on/off step detection in an explicitly selected aggregate load."""
from collections import defaultdict
from datetime import datetime
from math import isfinite
from statistics import median

from .temporal import as_utc

MAX_SAMPLES = 1800
MAX_GAP_SECONDS = 60
STEP_KW = 0.15


def repeated_steps(samples: tuple[tuple[datetime, float], ...]) -> dict:
    """Match sustained plateaus with a return to the same baseline. Never infer identity."""
    if len(samples) > MAX_SAMPLES:
        raise ValueError("sample limit")
    groups = defaultdict(list)
    gaps = 0
    intervals = []
    previous = None
    prior_kw = 0.0
    active = None
    contiguous = 0
    for stamp, value in samples:
        at = as_utc(stamp)
        if type(value) not in (int, float) or not isfinite(value) or not 0 <= value <= 1_000_000:
            raise ValueError("expected nonnegative kW")
        if previous is not None:
            seconds = (at - previous).total_seconds()
            if seconds <= 0:
                raise ValueError("unordered power samples")
            intervals.append(seconds)
            if seconds > MAX_GAP_SECONDS:
                gaps += 1
                active, contiguous = None, 0
        if contiguous:
            delta = value - prior_kw
            if active:
                start, baseline, power, count = active
                tolerance = min(0.10, 0.1 * power)
                if abs(value - baseline) <= tolerance:
                    duration = (at - start).total_seconds()
                    if count >= 3 and duration >= 30:
                        groups[round(power / 0.05)].append((power, duration))
                    active = None
                elif abs(value - baseline - power) <= tolerance:
                    active = (start, baseline, power, count + 1)
                else:
                    active = None
            elif contiguous >= 2 and delta >= STEP_KW:
                active = (at, prior_kw, delta, 1)
        contiguous += 1
        previous, prior_kw = at, value
    cadence = median(intervals) if intervals else None
    matches = []
    if cadence is not None and cadence <= MAX_GAP_SECONDS:
        for key, events in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
            if len(events) < 2:
                continue
            matches.append({
                "key": str(key), "power_kw": round(median(p for p, _ in events), 4),
                "events": len(events), "estimated_kwh": round(sum(p * s for p, s in events) / 3600, 5),
                "confidence": "moderate" if len(events) >= 4 and cadence <= 15 and not gaps else "low",
            })
    status = ("waiting" if len(samples) < 4 else "insufficient_resolution" if cadence > MAX_GAP_SECONDS
              else "ready" if matches else "no_pattern")
    return {"status": status, "samples": len(samples), "cadence_seconds": cadence,
            "gaps": gaps, "signatures": matches[:12]}
